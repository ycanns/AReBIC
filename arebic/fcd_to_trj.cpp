// Optional streaming accelerator for SUMO's gzipped Cartesian FCD output.
// Python supplies the lane map, checks the counts and writes the SSAM header.
// Build with python -m arebic.ssam. Requires little-endian C++14, Expat, zlib.
#include <expat.h>
#include <zlib.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

struct Car {
    std::int32_t id;
    int step = 0;
    double speed = 0;
};

// The SSAM 3.0 stream has no padding. Construct its 50 bytes explicitly.
static_assert(sizeof(float) == 4, "Expected IEEE single precision");
using Error = std::runtime_error;

double number(const char* value) {
    if (!value) throw Error("Missing FCD attribute");
    char* end;
    const double parsed = std::strtod(value, &end);
    if (end == value || *end || !std::isfinite(parsed)) throw Error("Invalid FCD number");
    return parsed;
}

struct Converter {
    std::ofstream out;
    XML_Parser parser;
    std::string error;
    std::unordered_map<std::string, std::pair<std::int32_t, int>> lanes;
    std::unordered_map<std::string, Car> cars;
    std::vector<std::string> names;
    int x0, y0, x1, y1;
    int steps = 0;
    std::int64_t records = 0;
    double length, width, time = 0, previous = 0, fastest = 0;
    bool root = false, in_step = false;

    void timestep(const char** fields) {
        previous = time;
        for (; *fields && std::strcmp(*fields, "time"); fields += 2) {}
        time = number(*fields ? fields[1] : nullptr);
        if (steps && time <= previous) throw Error("Non-increasing FCD time");
        const float t = static_cast<float>(time);
        out.put(2);
        out.write(reinterpret_cast<const char*>(&t), 4);
        ++steps;
        in_step = true;
    }

    void vehicle(const char** fields) {
        const char *id = nullptr, *lane = nullptr, *x = nullptr, *y = nullptr;
        const char *angle = nullptr, *speed = nullptr, *accel = nullptr;
        for (; *fields; fields += 2) {
            const char* key = fields[0];
            const char* value = fields[1];
            if (!std::strcmp(key, "id")) id = value;
            else if (!std::strcmp(key, "x")) x = value;
            else if (!std::strcmp(key, "y")) y = value;
            else if (!std::strcmp(key, "angle")) angle = value;
            else if (!std::strcmp(key, "speed")) speed = value;
            else if (!std::strcmp(key, "acceleration")) accel = value;
            else if (!std::strcmp(key, "lane")) lane = value;
        }
        if (!id || !*id || std::strpbrk(id, "\n\r") || !lane) throw Error("Invalid vehicle or lane ID");
        auto l = lanes.find(lane);
        if (l == lanes.end()) throw Error("Unknown FCD lane " + std::string(lane));
        auto& car = cars[id];
        if (car.step == steps) throw Error("Duplicate FCD vehicle " + std::string(id));
        if (!car.step) {
            names.emplace_back(id);
            car.id = static_cast<std::int32_t>(names.size());
        }
        const double v = number(speed);
        if (v < 0) throw Error("Negative FCD speed");
        const double a = accel ? number(accel) :
            car.step && car.step + 1 == steps ? (v - car.speed) / (time - previous) : 0.;
        car.step = steps;
        car.speed = v;
        fastest = std::max(fastest, v);
        constexpr double radians = 3.14159265358979323846 / 180.;
        const double heading = number(angle) * radians;
        const double fx = number(x), fy = number(y);
        const double rx = fx - length * std::sin(heading), ry = fy - length * std::cos(heading);
        const double cx = (fx + rx) / 2, cy = (fy + ry) / 2;
        if (cx < x0 || cx > x1 || cy < y0 || cy > y1)
            throw Error("Vehicle outside network " + std::string(id));
        char bytes[50];
        bytes[0] = 3;
        std::memcpy(bytes + 1, &car.id, 4);
        std::memcpy(bytes + 5, &l->second.first, 4);
        bytes[9] = static_cast<char>(l->second.second);
        const float values[] = {float(fx), float(fy), float(rx), float(ry), float(length),
                                float(width), float(v), float(a), 0.f, 0.f};
        for (float value : values) if (!std::isfinite(value)) throw Error("FCD float overflow");
        std::memcpy(bytes + 10, values, sizeof(values));
        out.write(bytes, sizeof(bytes));
        ++records;
    }

    static void start(void* context, const char* tag, const char** fields) {
        auto& c = *static_cast<Converter*>(context);
        try {
            if (!c.root && !std::strcmp(tag, "fcd-export")) c.root = true;
            else if (c.root && !c.in_step && !std::strcmp(tag, "timestep")) c.timestep(fields);
            else if (c.in_step && !std::strcmp(tag, "vehicle")) c.vehicle(fields);
            else throw Error("Unexpected FCD element " + std::string(tag));
        } catch (const std::exception& e) {
            c.error = e.what();
            XML_StopParser(c.parser, XML_FALSE);
        }
    }

    static void end(void* context, const char* tag) {
        if (!std::strcmp(tag, "timestep")) static_cast<Converter*>(context)->in_step = false;
    }

    void run(const char* source, const char* target) {
        const int marker = 1;
        if (*reinterpret_cast<const char*>(&marker) != 1) throw Error("Expected little-endian host");
        if (!(std::cin >> x0 >> y0 >> x1 >> y1 >> length >> width)) throw Error("Missing bounds");
        std::string name;
        int link, lane;
        while (std::cin >> link >> lane >> std::quoted(name)) {
            if (lane < 0 || lane > 255) throw Error("Lane index outside SSAM range");
            lanes.emplace(name, std::make_pair(link, lane));
        }
        out.exceptions(std::ios::failbit | std::ios::badbit);
        out.open(target, std::ios::binary);
        out.seekp(29);
        gzFile input = gzopen(source, "rb");
        if (!input) throw Error("Cannot read compressed FCD");
        gzbuffer(input, 256 * 1024);
        parser = XML_ParserCreate(nullptr);
        if (!parser) throw Error("Cannot initialize Expat");
        XML_SetUserData(parser, this);
        XML_SetElementHandler(parser, start, end);
        for (;;) {
            const int size = 256 * 1024;
            void* buf = XML_GetBuffer(parser, size);
            if (!buf) throw Error("Cannot allocate input buffer");
            int n = gzread(input, buf, size);
            if (n < 0) throw Error("Corrupt gzip stream");
            if (XML_ParseBuffer(parser, n, n == 0) == XML_STATUS_ERROR)
                throw Error(error.empty() ? XML_ErrorString(XML_GetErrorCode(parser)) : error);
            if (!n) break;
        }
        XML_ParserFree(parser);
        if (gzclose(input) != Z_OK) throw Error("Incomplete gzip stream");
        out.close();
        if (!steps) throw Error("No timesteps in FCD");
        std::cout << steps << ' ' << records << ' ' << names.size() << ' '
                  << std::setprecision(17) << fastest << '\n';
        for (const auto& id : names) std::cout << id << '\n';
    }
};
}

int main(int argc, char** argv) {
    try {
        if (argc != 3) throw Error("Expected FCD and TRJ paths");
        Converter().run(argv[1], argv[2]);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
