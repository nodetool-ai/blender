// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
//
// Standalone benchmark for Blender's exact Boolean kernel.
// No Mesh ID, BKE, dependency graph, WM, GPU, editor or Python runtime.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <map>
#include <numbers>
#include <stdexcept>
#include <utility>
#include <vector>

#include "BLI_mesh_boolean.hh"
#include "BLI_task_c.hh"
#include "BLI_threads.hh"
#include "CLG_log.h"

namespace blender::agent {
using namespace meshintersect;

struct Kernel {
  Kernel()
  {
    CLG_init();
    CLG_output_set(stderr);
    BLI_threadapi_init();
    BLI_task_scheduler_init();
  }
  ~Kernel()
  {
    BLI_task_scheduler_exit();
    BLI_threadapi_exit();
    CLG_exit();
  }
};

struct Input {
  IMeshArena arena;
  Vector<Face *> faces;
  int original_vertex = 0;

  const Vert *vertex(double x, double y, double z)
  {
    return arena.add_or_find_vert(double3(x,y,z), original_vertex++);
  }

  void face(Span<const Vert *> verts)
  {
    const int orig = int(faces.size());
    Array<int> edge_orig(verts.size());
    for (int i = 0; i < verts.size(); ++i) edge_orig[i] = orig*512+i;
    faces.append(arena.add_face(verts, orig, edge_orig));
  }

  void plate()
  {
    const Vert *v[] = {
      vertex(-40,-20,-3), vertex(40,-20,-3), vertex(40,20,-3), vertex(-40,20,-3),
      vertex(-40,-20,3), vertex(40,-20,3), vertex(40,20,3), vertex(-40,20,3)};
    face({v[3],v[2],v[1],v[0]});
    face({v[4],v[5],v[6],v[7]});
    face({v[0],v[1],v[5],v[4]});
    face({v[1],v[2],v[6],v[5]});
    face({v[2],v[3],v[7],v[6]});
    face({v[3],v[0],v[4],v[7]});
  }

  void cylinder(double x, double y, int n)
  {
    Vector<const Vert *> bottom, top, reversed;
    for (int i = 0; i < n; ++i) {
      const double angle = 2*std::numbers::pi_v<double>*i/n;
      const double px = x+std::cos(angle), py = y+std::sin(angle);
      bottom.append(vertex(px,py,-5));
      top.append(vertex(px,py,5));
    }
    for (int i = n-1; i >= 0; --i) reversed.append(bottom[i]);
    face(reversed);
    face(top);
    for (int i = 0; i < n; ++i) {
      const int j = (i+1)%n;
      face({bottom[i],bottom[j],top[j],top[i]});
    }
  }
};

struct Metrics {
  int vertices = 0, faces = 0, edges = 0;
  double volume = 0;
  bool closed = false;
};

static Metrics inspect(IMesh &mesh)
{
  mesh.populate_vert();
  // Check each undirected edge has exactly two opposite directed uses.
  std::map<std::pair<int,int>, std::pair<int,int>> incidence;
  double volume6 = 0;
  for (const Face *f : mesh.faces()) {
    if (f->size() < 3) throw std::runtime_error("degenerate face");
    for (int i = 0; i < f->size(); ++i) {
      const int a = (*f)[i]->id, b = (*f)[f->next_pos(i)]->id;
      if (a == b) throw std::runtime_error("degenerate edge");
      auto &use = incidence[std::minmax(a,b)];
      ++use.first;
      use.second += a < b ? 1 : -1;
    }
    const double3 a = (*f)[0]->co;
    for (int i = 1; i+1 < f->size(); ++i) {
      const double3 b = (*f)[i]->co, c = (*f)[i+1]->co;
      volume6 += a.x*(b.y*c.z-b.z*c.y)+a.y*(b.z*c.x-b.x*c.z)+a.z*(b.x*c.y-b.y*c.x);
    }
  }
  const bool closed = !incidence.empty() && std::all_of(
    incidence.begin(), incidence.end(), [](const auto &entry) {
      return entry.second.first == 2 && entry.second.second == 0;
    });
  return {mesh.vert_size(), mesh.face_size(), int(incidence.size()), volume6/6.0, closed};
}

static void benchmark(int holes, int repetitions)
{
  std::vector<double> samples;
  Metrics metrics;
  using Clock = std::chrono::steady_clock;
  for (int run = -1; run < repetitions; ++run) {
    Input input;
    input.plate();
    for (int i = 0; i < holes; ++i) {
      input.cylinder((i%10)*6-27, (i/10)*3.5-15.75, 32);
    }
    IMesh in(input.faces);
    const auto start = Clock::now();
    IMesh out = boolean_mesh(in, BoolOpType::Difference, 2,
      [](int original_face) { return original_face < 6 ? 0 : 1; },
      false, false, nullptr, &input.arena);
    const double ms = std::chrono::duration<double,std::milli>(Clock::now()-start).count();
    metrics = inspect(out);
    const double expected = 80*40*6 - holes*6*16*std::sin(2*std::numbers::pi_v<double>/32);
    if (!metrics.closed || std::abs(metrics.volume-expected)>0.1) {
      throw std::runtime_error("Boolean result failed oriented-edge/volume verification");
    }
    if (run >= 0) samples.push_back(ms);
  }
  std::sort(samples.begin(),samples.end());
  std::cout << std::setprecision(10)
            << "{\"holes\":" << holes << ",\"median_ms\":" << samples[samples.size()/2]
            << ",\"vertices\":" << metrics.vertices << ",\"faces\":" << metrics.faces
            << ",\"edges\":" << metrics.edges << ",\"volume\":" << metrics.volume
            << ",\"closed_oriented_edges\":true,\"samples_ms\":[";
  for (size_t i = 0; i < samples.size(); ++i) {
    if (i) std::cout << ',';
    std::cout << samples[i];
  }
  std::cout << "]}\n";
}
} // namespace blender::agent

int main(int argc, char **argv)
{
  try {
    blender::agent::Kernel runtime;
    const int reps = argc > 1 ? std::stoi(argv[1]) : 7;
    const int holes = argc > 2 ? std::stoi(argv[2]) : 0;
    if (reps < 1 || reps > 100 || holes < 0 || holes > 100) {
      throw std::runtime_error("usage: blender-agent-kernel [repetitions 1-100] [holes 0-100]");
    }
    if (holes != 0) blender::agent::benchmark(holes,reps);
    else for (int n : {1,20,100}) blender::agent::benchmark(n,reps);
    return 0;
  }
  catch (const std::exception &e) {
    std::cerr << "blender-agent-kernel: " << e.what() << '\n';
    return 1;
  }
}
