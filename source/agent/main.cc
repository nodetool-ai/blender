// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#include "geometry.hh"

#include <cmath>
#include <iostream>
#include <filesystem>
#include <optional>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

namespace blender::agent {
using Solver = geometry::boolean::Solver;
using Scene = std::map<std::string, Part>;

static float3 vec3(const Json &v)
{
  if (!v.is_array() || v.size() != 3) throw std::runtime_error("expected a 3-vector");
  float3 result;
  for (int i = 0; i < 3; ++i) {
    result[i] = v.at(i).get<float>();
    if (!std::isfinite(result[i]) || std::abs(result[i]) > 1e6f) {
      throw std::runtime_error("invalid vector component");
    }
  }
  return result;
}

static std::string name(const Json &value)
{
  const auto id = value.get<std::string>();
  if (id.empty() || id.size() > 128) throw std::runtime_error("invalid part name");
  return id;
}

static Solver parse_solver(const std::string &value)
{
  if (value == "manifold") return Solver::Manifold;
  if (value == "exact") return Solver::MeshArr;
  if (value == "float") return Solver::Float;
  throw std::runtime_error("solver must be manifold, exact or float");
}

class Session {
  Scene parts_;
  std::vector<Scene> undo_;
  uint64_t revision_ = 0;
  Solver solver_;
  std::optional<std::filesystem::path> output_dir_;

  void commit(Scene next)
  {
    undo_.push_back(parts_);
    if (undo_.size() > 16) undo_.erase(undo_.begin());
    parts_ = std::move(next);
    ++revision_;
  }

 public:
  explicit Session(Solver solver, std::optional<std::filesystem::path> output_dir)
      : solver_(solver), output_dir_(std::move(output_dir)) {}

  Json observe(const Scene &scene) const
  {
    Json result = Json::object();
    for (const auto &[id, part] : scene) result[id] = inspect(part);
    return result;
  }

  Json eval(const Json &args)
  {
    if (args.contains("base_revision") && args.at("base_revision").get<uint64_t>() != revision_) {
      throw std::runtime_error("stale base revision");
    }
    const auto &ops = args.at("operations");
    if (!ops.is_array() || ops.empty() || ops.size() > 256) {
      throw std::runtime_error("expected 1–256 operations");
    }
    Scene next = parts_;
    Scene changed;
    for (const auto &op : ops) {
      const auto kind = op.at("op").get<std::string>();
      const auto id = name(op.at("id"));
      Part part;
      if (kind == "box") {
        part.mesh = box(vec3(op.at("size")));
      }
      else if (kind == "cylinder") {
        part.mesh = cylinder(op.at("radius").get<float>(), op.at("height").get<float>(),
                             op.value("segments", 32));
      }
      else if (kind == "instance") {
        part = next.at(name(op.at("source")));
      }
      else if (kind == "difference") {
        const auto &base = next.at(name(op.at("base")));
        const auto &ids = op.at("cutters");
        if (!ids.is_array() || ids.empty() || ids.size() > 256) {
          throw std::runtime_error("expected 1–256 cutter names");
        }
        std::vector<Part> cutters;
        for (const auto &cutter : ids) cutters.push_back(next.at(name(cutter)));
        part = {difference(base, cutters, solver_), base.at};
      }
      else if (kind == "remove") {
        if (next.erase(id) == 0) throw std::runtime_error("part not found");
        changed.erase(id);
        continue;
      }
      else {
        throw std::runtime_error("unknown operation: " + kind);
      }
      if (op.contains("at")) part.at = vec3(op.at("at"));
      const Json check = inspect(part);
      if (!check.at("closed_edges").get<bool>()) {
        throw std::runtime_error("part has empty or non-closed edge topology: " + id);
      }
      next[id] = part;
      changed[id] = part;
      if (next.size() > 2048) throw std::runtime_error("scene part limit exceeded");
    }
    Json removed = Json::array();
    for (const auto &[id, part] : parts_) {
      if (!next.contains(id)) removed.push_back(id);
    }
    /* No mutation of the committed scene until parsing, execution and
     * validation are all successful. Mesh data is shared read-only. */
    Json delta = observe(changed);
    commit(std::move(next));
    return {{"revision", revision_}, {"changed", delta}, {"removed", removed}};
  }

  Json call(const std::string &tool, const Json &args)
  {
    if (tool == "eval") return eval(args);
    if (tool == "inspect") {
      if (args.contains("id")) {
        const auto id = name(args.at("id"));
        return {{"revision", revision_}, {"parts", {{id, inspect(parts_.at(id))}}}};
      }
      return {{"revision", revision_}, {"parts", observe(parts_)}};
    }
    if (tool == "export") {
      if (!output_dir_) throw std::runtime_error("export requires --output-dir");
      const auto id = name(args.at("id"));
      const auto file = args.at("filename").get<std::string>();
      const std::filesystem::path leaf(file);
      if (file.empty() || file.size()>128 || leaf.has_parent_path() ||
          leaf.extension()!=".glb" || leaf.filename()!=leaf ||
          file.find('\\')!=std::string::npos) {
        throw std::runtime_error("export requires a simple .glb filename");
      }
      const auto path = *output_dir_ / leaf;
      if (std::filesystem::symlink_status(path).type()!=std::filesystem::file_type::not_found) {
        throw std::runtime_error("output already exists");
      }
      export_glb(parts_.at(id), path.string());
      return {{"revision",revision_},{"path",path.string()},
              {"bytes",std::filesystem::file_size(path)}};
    }
    if (tool == "tx") {
      const auto action = args.at("action").get<std::string>();
      if (action == "undo") {
        if (undo_.empty()) throw std::runtime_error("no undo history");
        parts_ = std::move(undo_.back());
        undo_.pop_back();
        ++revision_;
      }
      else if (action == "reset") {
        commit({});
      }
      else throw std::runtime_error("unknown transaction action");
      return {{"revision", revision_}, {"parts", observe(parts_)}};
    }
    throw std::runtime_error("unknown tool");
  }
};

static Json tools_list(bool allow_export)
{
  // Operation-specific validation is performed by eval before commit.
  Json tools = Json::parse(R"json([
    {"name":"eval","description":"Execute 1–256 operations atomically. Operations: box {op,id,size:[x,y,z],at?}; cylinder {op,id,radius,height,segments?,at?}; instance {op,id,source,at?}; difference {op,id,base,cutters:[id,...],at?}; remove {op,id}. Positive sizes, centered primitives, Z-up. Returns revision and delta.",
     "inputSchema":{"type":"object","properties":{"base_revision":{"type":"integer","minimum":0},"operations":{"type":"array","minItems":1,"maxItems":256,"items":{"type":"object","required":["op","id"],"properties":{"op":{"enum":["box","cylinder","instance","difference","remove"]},"id":{"type":"string"},"size":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"at":{"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3},"radius":{"type":"number"},"height":{"type":"number"},"segments":{"type":"integer"},"source":{"type":"string"},"base":{"type":"string"},"cutters":{"type":"array","items":{"type":"string"}}}}}},"required":["operations"],"additionalProperties":false}},
    {"name":"inspect","description":"Inspect part or scene bounds, volume, counts and edge topology. Closed edges alone do not prove manifoldness.","inputSchema":{"type":"object","properties":{"id":{"type":"string"}},"additionalProperties":false}},
    {"name":"tx","description":"Undo the previous committed batch or reset the scene.","inputSchema":{"type":"object","properties":{"action":{"enum":["undo","reset"]}},"required":["action"],"additionalProperties":false}}
  ])json");
  if (allow_export) tools.push_back(Json::parse(R"json(
    {"name":"export","description":"Write a part as a new GLB file in the configured output directory.",
     "inputSchema":{"type":"object","properties":{"id":{"type":"string"},"filename":{"type":"string"}},"required":["id","filename"],"additionalProperties":false}}
  )json"));
  return tools;
}

static void mcp(Solver solver, std::optional<std::filesystem::path> output_dir)
{
  Session session(solver, output_dir);
  std::string line;
  while (std::getline(std::cin, line)) {
    Json response = {{"jsonrpc", "2.0"}, {"id", nullptr}};
    try {
      if (line.size() > 1024*1024) throw std::runtime_error("frame too large");
      const auto req = Json::parse(line);
      if (!req.is_object()) throw std::runtime_error("expected JSON-RPC request object");
      if (!req.contains("id")) continue; // Notifications have no reply.
      response["id"] = req.at("id");
      const auto method = req.at("method").get<std::string>();
      const auto params = req.value("params", Json::object());
      if (method == "initialize") {
        response["result"] = {{"protocolVersion", "2024-11-05"},
                              {"capabilities", {{"tools", Json::object()}}},
                              {"serverInfo", {{"name","blender-agent"},{"version","0.1.0"}}}};
      }
      else if (method == "ping") response["result"] = Json::object();
      else if (method == "tools/list") response["result"] = {{"tools", tools_list(output_dir.has_value())}};
      else if (method == "tools/call") {
        bool error = false;
        Json output;
        try {
          output = session.call(params.at("name"), params.value("arguments", Json::object()));
        }
        catch (const std::exception &e) {
          error = true;
          output = {{"error", e.what()}};
        }
        response["result"] = {{"content", Json::array({{{"type","text"},{"text",output.dump()}}})},
                              {"isError", error}};
      }
      else response["error"] = {{"code", -32601}, {"message", "method not found"}};
    }
    catch (const std::exception &e) {
      response["error"] = {{"code", -32600}, {"message", e.what()}};
    }
    std::cout << response.dump() << std::endl;
  }
}
} // namespace blender::agent

int main(int argc, char **argv)
{
  using namespace blender::agent;
  try {
    if (argc < 2) {
      std::cerr << "usage: blender-agent --mcp [manifold|exact|float] [--output-dir DIR]\n"
                   "       blender-agent --benchmark [solver] [repetitions]\n"
                   "       blender-agent --demo output.glb [solver]\n";
      return 2;
    }
    const std::string mode = argv[1];
    if (mode != "--mcp" && mode != "--benchmark" && mode != "--demo") {
      throw std::runtime_error("unknown mode");
    }
    #ifdef AGENT_DEFAULT_EXACT
    constexpr const char *default_solver = "exact";
#else
    constexpr const char *default_solver = "manifold";
#endif
    const auto solver = parse_solver(mode == "--demo" ?
                                     (argc > 3 ? argv[3] : default_solver) :
                                     (argc > 2 ? argv[2] : default_solver));
    Runtime runtime;
    if (mode == "--mcp") {
      std::optional<std::filesystem::path> dir;
      if (argc>3) {
        if (argc!=5 || std::string(argv[3])!="--output-dir") {
          throw std::runtime_error("expected --output-dir DIR");
        }
        dir=std::filesystem::canonical(argv[4]);
        if (!std::filesystem::is_directory(*dir)) throw std::runtime_error("output dir missing");
      }
      mcp(solver,dir);
    }
    else if (mode == "--benchmark") {
      int reps = argc > 3 ? std::stoi(argv[3]) : 7;
      if (reps < 1 || reps > 100) throw std::runtime_error("repetitions must be 1–100");
      std::cout << benchmark(solver, reps).dump(2) << '\n';
    }
    else {
      if (argc < 3) throw std::runtime_error("missing output file");
      Part plate{box({80,40,6})};
      Part bit{cylinder(3,10,64)};
      Part output{difference(plate, {bit}, solver)};
      auto result = inspect(output);
      if (!result.at("closed_edges").get<bool>()) throw std::runtime_error("invalid demo");
      export_glb(output, argv[2]);
      std::cout << result.dump(2) << '\n';
    }
    return 0;
  }
  catch (const std::exception &e) {
    std::cerr << "blender-agent: " << e.what() << '\n';
    return 1;
  }
}
