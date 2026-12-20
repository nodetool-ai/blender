// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
//
// Mesh-only backend. Retain the exact coordinates from Blender's IMeshArena
// between edits. No Mesh IDs or Blender application initialization.
#include "geometry.hh"
#include "glb.hh"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <map>
#include <numbers>
#include <stdexcept>

#include "BLI_mesh_intersect.hh"
#include "BLI_mesh_boolean.hh"
#include "BLI_task_c.hh"
#include "BLI_threads.hh"
#include "CLG_log.h"

namespace blender::agent {
using namespace meshintersect;

struct Geometry {
  IMeshArena arena;
  IMesh mesh;
};

struct Builder {
  std::shared_ptr<Geometry> geometry = std::make_shared<Geometry>();
  Vector<Face *> faces;

  const Vert *vertex(const double3 &v)
  {
    return geometry->arena.add_or_find_vert(v, NO_INDEX);
  }

  void face(Span<const Vert *> verts)
  {
    const int original = int(faces.size());
    Array<int> edges(verts.size(), NO_INDEX);
    faces.append(geometry->arena.add_face(verts, original, edges));
  }

  MeshRef finish()
  {
    geometry->mesh = IMesh(faces);
    return geometry;
  }
};

Runtime::Runtime()
{
  CLG_init();
  CLG_output_set(stderr);
  BLI_threadapi_init();
  BLI_task_scheduler_init();
}
Runtime::~Runtime()
{
  BLI_task_scheduler_exit();
  BLI_threadapi_exit();
  CLG_exit();
}

static bool positive(float value)
{
  return std::isfinite(value) && value > 0 && value <= 1e6f;
}

MeshRef box(const float3 &size)
{
  if (!positive(size.x) || !positive(size.y) || !positive(size.z)) {
    throw std::runtime_error("invalid box size");
  }
  Builder b;
  const double x=size.x/2.0, y=size.y/2.0, z=size.z/2.0;
  const Vert *v[] = {b.vertex({-x,-y,-z}), b.vertex({x,-y,-z}),
                    b.vertex({x,y,-z}), b.vertex({-x,y,-z}),
                    b.vertex({-x,-y,z}), b.vertex({x,-y,z}),
                    b.vertex({x,y,z}), b.vertex({-x,y,z})};
  b.face({v[3],v[2],v[1],v[0]});
  b.face({v[4],v[5],v[6],v[7]});
  b.face({v[0],v[1],v[5],v[4]});
  b.face({v[1],v[2],v[6],v[5]});
  b.face({v[2],v[3],v[7],v[6]});
  b.face({v[3],v[0],v[4],v[7]});
  return b.finish();
}

MeshRef cylinder(float radius, float height, int n)
{
  if (!positive(radius) || !positive(height) || n < 3 || n > 512) {
    throw std::runtime_error("invalid cylinder dimensions or segment count");
  }
  Builder b;
  Vector<const Vert *> bottom, top, reversed;
  for (int i=0; i<n; ++i) {
    const double a = 2*std::numbers::pi_v<double>*i/n;
    const double x = radius*std::cos(a), y = radius*std::sin(a);
    bottom.append(b.vertex({x,y,-height/2.0}));
    top.append(b.vertex({x,y,height/2.0}));
  }
  for (int i=n-1; i>=0; --i) reversed.append(bottom[i]);
  b.face(reversed);
  b.face(top);
  for (int i=0; i<n; ++i) {
    int j=(i+1)%n;
    b.face({bottom[i],bottom[j],top[j],top[i]});
  }
  return b.finish();
}

MeshRef difference(const Part &base, const std::vector<Part> &cutters,
                   geometry::boolean::Solver solver)
{
  if (solver != geometry::boolean::Solver::MeshArr) {
    throw std::runtime_error("mesh-only backend supports exact solver only");
  }
  if (cutters.empty() || cutters.size() > 256) throw std::runtime_error("invalid cutters");
  Builder b;
  auto append = [&](const Part &part) {
    float3 offset = part.at-base.at;
    const mpq3 translation{mpq_class(double(offset.x)),mpq_class(double(offset.y)),
                           mpq_class(double(offset.z))};
    for (const Face *f : part.mesh->mesh.faces()) {
      Vector<const Vert *> vs;
      for (const Vert *v : *f) {
        vs.append(b.geometry->arena.add_or_find_vert(v->co_exact+translation,NO_INDEX));
      }
      b.face(vs);
    }
  };
  append(base);
  const int base_faces = b.faces.size();
  for (const Part &part : cutters) append(part);
  IMesh input(b.faces);
  // Treat all cutters as one operand. Self intersection is enabled so that
  // overlapping cutters are combined by the exact solver.
  b.geometry->mesh = boolean_mesh(input, BoolOpType::Difference, 2,
      [base_faces](int orig) { return orig < base_faces ? 0 : 1; },
      true, false, nullptr, &b.geometry->arena);
  return b.geometry;
}

Json inspect(const Part &part)
{
  const auto &mesh = part.mesh->mesh;
  std::map<std::pair<int,int>, std::pair<int,int>> incidence;
  std::map<int,double3> verts;
  int tris=0;
  double volume6=0;
  for (const Face *f : mesh.faces()) {
    if (f->size()<3) throw std::runtime_error("degenerate face");
    tris += f->size()-2;
    for (int i=0; i<f->size(); ++i) {
      auto a=(*f)[i], b=(*f)[f->next_pos(i)];
      verts.emplace(a->id,a->co);
      if (a->id==b->id) throw std::runtime_error("degenerate edge");
      auto &use=incidence[std::minmax(a->id,b->id)];
      ++use.first;
      use.second += a->id<b->id ? 1 : -1;
    }
    const double3 a=(*f)[0]->co;
    for (int i=1;i+1<f->size();++i) {
      const auto b=(*f)[i]->co,c=(*f)[i+1]->co;
      volume6+=a.x*(b.y*c.z-b.z*c.y)+a.y*(b.z*c.x-b.x*c.z)+a.z*(b.x*c.y-b.y*c.x);
    }
  }
  int boundary=0,nonmanifold=0;
  for (const auto &[edge,use]:incidence) {
    boundary+=use.first==1;
    nonmanifold+=use.first!=2 || use.second!=0;
  }
  Json bounds=nullptr;
  if (!verts.empty()) {
    auto lo=verts.begin()->second, hi=lo;
    for (const auto &[id,v]:verts) {
      for (int i=0;i<3;++i) {
        if (!std::isfinite(v[i])) throw std::runtime_error("nonfinite coordinate");
        lo[i]=std::min(lo[i],v[i]);
        hi[i]=std::max(hi[i],v[i]);
      }
    }
    bounds={{lo.x+part.at.x,lo.y+part.at.y,lo.z+part.at.z},
            {hi.x+part.at.x,hi.y+part.at.y,hi.z+part.at.z}};
  }
  return {{"vertices",verts.size()},{"edges",incidence.size()},{"faces",mesh.face_size()},
          {"triangles",tris},{"bounds",bounds},{"boundary_edges",boundary},
          {"non_manifold_edges",nonmanifold},{"closed_edges",!incidence.empty()&&nonmanifold==0},
          {"signed_volume",volume6/6.0}};
}

void export_glb(const Part &part, const std::string &path)
{
  // Triangulate a detached copy so the committed geometry remains immutable.
  Builder b;
  for (const Face *f : part.mesh->mesh.faces()) {
    Vector<const Vert *> vs;
    for (const Vert *v : *f) {
      vs.append(b.geometry->arena.add_or_find_vert(v->co_exact,NO_INDEX));
    }
    b.face(vs);
  }
  IMesh input(b.faces);
  IMesh triangles=triangulate_polymesh(input,&b.geometry->arena);
  triangles.populate_vert();
  std::vector<float3> positions;
  std::vector<int3> indices;
  for (const Vert *v : triangles.vertices()) positions.emplace_back(float3(v->co));
  for (const Face *f : triangles.faces()) {
    if (!f->is_tri()) throw std::runtime_error("triangulation failed");
    indices.emplace_back(triangles.lookup_vert((*f)[0]),triangles.lookup_vert((*f)[1]),
                         triangles.lookup_vert((*f)[2]));
  }
  write_glb(positions,indices,part.at,path);
}

Json benchmark(geometry::boolean::Solver solver, int reps)
{
  using Clock = std::chrono::steady_clock;
  Json results = Json::array();
  for (int n : {1,20,100}) {
    Part base{box({80,40,6})};
    auto bit=cylinder(1,10,32);
    std::vector<Part> cutters;
    for (int i=0;i<n;++i) cutters.push_back({bit,{float(i%10)*6-27,float(i/10)*3.5f-15.75f,0}});
    Json metrics;
    std::vector<double> times;
    for (int run=-1;run<reps;++run) {
      auto t=Clock::now();
      Part result{difference(base,cutters,solver)};
      double ms=std::chrono::duration<double,std::milli>(Clock::now()-t).count();
      metrics=inspect(result);
      if (run>=0) times.push_back(ms);
      double expected=80*40*6-n*6*16*std::sin(2*std::numbers::pi_v<double>/32);
      if (!metrics.at("closed_edges").get<bool>() ||
          std::abs(metrics.at("signed_volume").get<double>()-expected)>0.1) {
        throw std::runtime_error("benchmark result failed edge/volume verification");
      }
    }
    std::sort(times.begin(),times.end());
    results.push_back({{"holes",n},{"median_ms",times[times.size()/2]},
                       {"samples_ms",times},{"geometry",metrics}});
  }
  return results;
}
} // namespace blender::agent
