#include "utils.h"
#include <gpolylla/partition.h>
#include <map>
#include <set>

using namespace Polylla;

class CavityTest : public ::testing::Test
{
  protected:
    CavityAlgorithm algorithm;
};

TEST_F(CavityTest, CavityAlgorithmExecution)
{
    // Run the cavity algorithm
    PolyMesh result = algorithm(BASIC_MESH);

    // Verify the result is not empty
    EXPECT_FALSE(result.vertices.empty());
    EXPECT_FALSE(result.faces.empty());
    EXPECT_FALSE(result.tetras.empty());
    EXPECT_FALSE(result.cells.empty());

    // The result should contain the original vertices
    EXPECT_EQ(result.vertices.size(), BASIC_MESH.vertices.size());
}

TEST_F(CavityTest, BasicPolyMeshCreation)
{
    PolyMesh result = algorithm(BASIC_MESH);
    checkSimilar(result.vertices, BASIC_POLY_MESH.vertices, "Vertices");
    checkSimilar(result.faces, BASIC_POLY_MESH.faces, "Faces");
    checkSimilar(result.tetras, BASIC_POLY_MESH.tetras, "Tetras");
    checkSimilar(result.cells, BASIC_POLY_MESH.cells, "Cells");
}

namespace
{
Mesh meshWithIncidence(std::vector<Vertex> vertices, const std::vector<std::array<int, 4>> &tetras)
{
    Mesh mesh;
    mesh.vertices = std::move(vertices);
    std::map<std::array<int, 3>, int> faces;
    for (const auto &corners : tetras)
    {
        int ti = mesh.tetras.size();
        auto &tet = mesh.tetras.emplace_back(corners);
        for (int i = 0; i < 4; ++i)
        {
            std::array<int, 3> triangle = {corners[(i + 1) % 4], corners[(i + 2) % 4], corners[(i + 3) % 4]};
            std::sort(triangle.begin(), triangle.end());
            auto [face, inserted] = faces.try_emplace(triangle, mesh.faces.size());
            tet.faces[i] = face->second;
            if (inserted)
                mesh.faces.emplace_back(triangle, std::array<int, 2>{ti, -1});
            else
                mesh.faces[face->second].tetras[1] = ti;
        }
    }
    return mesh;
}

enum class Boundary
{
    Manifold,
    EdgePinch,
    VertexPinch
};

Boundary boundary(const PolyMesh &mesh, const Polyhedron &cell)
{
    std::map<std::pair<int, int>, int> edges;
    std::map<int, std::multimap<int, int>> links;
    for (int fi : cell.faces)
    {
        const auto &vertices = mesh.faces[fi].vertices;
        for (int i = 0; i < 3; ++i)
        {
            int a = vertices[i], b = vertices[(i + 1) % 3], c = vertices[(i + 2) % 3];
            ++edges[std::minmax(a, b)];
            links[a].emplace(b, c);
            links[a].emplace(c, b);
        }
    }
    for (const auto &[edge, uses] : edges)
        if (uses != 2)
            return Boundary::EdgePinch;
    for (const auto &[vertex, link] : links)
    {
        std::vector<int> pending{link.begin()->first};
        std::set<int> reached{pending.front()};
        while (!pending.empty())
        {
            auto [first, last] = link.equal_range(pending.back());
            pending.pop_back();
            for (auto it = first; it != last; ++it)
                if (reached.insert(it->second).second)
                    pending.push_back(it->second);
        }
        for (const auto &[a, b] : link)
            if (!reached.contains(a))
                return Boundary::VertexPinch;
    }
    return Boundary::Manifold;
}

void checkGrowth(const Mesh &mesh, Boundary pinch)
{
    CavityAlgorithm algorithm;
    algorithm.growth = CavityAlgorithm::Growth::Legacy;
    const auto legacy = algorithm(mesh);
    ASSERT_EQ(legacy.cells.size(), 1u);
    EXPECT_EQ(boundary(legacy, legacy.cells.front()), pinch);
    EXPECT_NO_THROW(validatePartition(legacy));

    algorithm.growth = CavityAlgorithm::Growth::Ball;
    for (auto order : {CavityAlgorithm::SeedOrder::Ascending, CavityAlgorithm::SeedOrder::Descending,
                       CavityAlgorithm::SeedOrder::Index, CavityAlgorithm::SeedOrder::Random})
    {
        algorithm.seedOrder = order;
        const auto fixed = algorithm(mesh);
        EXPECT_GT(fixed.cells.size(), 1u);
        EXPECT_NO_THROW(validatePartition(fixed));
        std::vector<int> uses(mesh.tetras.size());
        for (const auto &cell : fixed.cells)
        {
            EXPECT_EQ(boundary(fixed, cell), Boundary::Manifold);
            for (int ti : cell.cells)
                ++uses.at(ti);
        }
        EXPECT_EQ(uses, std::vector<int>(mesh.tetras.size(), 1));
    }
}
} // namespace

TEST_F(CavityTest, RejectsEdgePinch)
{
    // Subcomplex extracted from a synthetic C1 Poisson cavity.
    const auto mesh = meshWithIncidence(
        {
            Vertex(0.970608951636, 0.0659292670783, 0.634448825971),
            Vertex(0.992706337691, 0.213085503163, 0.71628978628),
            Vertex(0.982994597002, 0.0649552808464, 0.546289921643),
            Vertex(0.958239746897, 0.0307106069057, 0.808378002403),
            Vertex(0.996510267233, 0.102114765024, 0.931036248342),
            Vertex(1, 0, 1),
        },
        {
            {3, 1, 4, 0},
            {0, 2, 5, 3},
            {0, 1, 4, 2},
            {3, 0, 4, 5},
        });
    checkGrowth(mesh, Boundary::EdgePinch);
}

TEST_F(CavityTest, RejectsVertexPinch)
{
    // Subcomplex extracted from a synthetic C1 Poisson cavity.
    const auto mesh = meshWithIncidence(
        {
            Vertex(0.423540151707, 0.574772061161, 0.502930865463),
            Vertex(0.357513648528, 0.600862599679, 0.499429509533),
            Vertex(0.431097141569, 0.643618103509, 0.482658148405),
            Vertex(0.382007788634, 0.642413294247, 0.524118155719),
            Vertex(0.387804522627, 0.5998421938, 0.451562378685),
            Vertex(0.375628269127, 0.634196843058, 0.480426963332),
            Vertex(0.386923543934, 0.598636277644, 0.534175761482),
            Vertex(0.435276442561, 0.621871735025, 0.518910575665),
        },
        {
            {7, 6, 3, 5},
            {0, 5, 7, 2},
            {7, 5, 3, 2},
            {6, 1, 3, 5},
            {5, 1, 0, 6},
            {5, 2, 0, 4},
            {5, 4, 0, 1},
        });
    checkGrowth(mesh, Boundary::VertexPinch);
}

TEST_F(CavityTest, RejectsCoplanarTetrahedronInBothModes)
{
    const auto mesh =
        meshWithIncidence({Vertex(0, 0, 0), Vertex(1, 0, 0), Vertex(0, 1, 0), Vertex(1, 1, 0)}, {{0, 1, 2, 3}});
    EXPECT_THROW(algorithm(mesh), std::runtime_error);
    algorithm.growth = CavityAlgorithm::Growth::Legacy;
    EXPECT_THROW(algorithm(mesh), std::runtime_error);
}
