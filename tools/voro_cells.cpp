#include <iomanip>
#include <iostream>
#include <string>
#include <vector>
#include <voro++.hh>

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    const int blocks = std::stoi(argv[1]);
    voro::container cube(0, 1, 0, 1, 0, 1, blocks, blocks, blocks, false, false, false, 8);
    int id;
    double x, y, z;
    while (std::cin >> id >> x >> y >> z)
        cube.put(id, x, y, z);
    voro::c_loop_all loop(cube);
    voro::voronoicell cell;
    std::vector<double> vertices;
    std::vector<int> faces;
    std::cout << std::setprecision(17);
    if (loop.start())
        do
        {
            if (!cube.compute_cell(cell, loop))
                return 1;
            loop.pos(x, y, z);
            cell.vertices(x, y, z, vertices);
            cell.face_vertices(faces);
            for (double coordinate : vertices)
                std::cout << coordinate << ' ';
            std::cout << '|';
            for (int index : faces)
                std::cout << ' ' << index;
            std::cout << '\n';
        } while (loop.inc());
    return 0;
}
