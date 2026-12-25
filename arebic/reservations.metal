#include <metal_stdlib>
using namespace metal;

// One SIMD group processes requests in FIFO order. Threads compete for the
// latest feasible time across a lane (slot 0) and the vehicle's path cells.
// A zero resource denotes padding. Times are relative picoseconds.
struct Slot {
    ulong resource;
    ulong front;
    ulong rear;
};

// Metal does not provide a 64-bit simd_max. Compare high words first,
// then take the maximum low word only among the winning threads.
inline ulong latest(ulong time) {
    uint high = uint(time >> 32);
    uint best = simd_max(high);
    uint low = simd_max(high == best ? uint(time) : 0u);
    return (ulong(best) << 32) | ulong(low);
}

kernel void reserve(device const Slot *requests [[buffer(0)]],
                    device ulong *arrivals [[buffer(1)]],
                    constant uint &count [[buffer(2)]],
                    uint slot [[thread_index_in_threadgroup]]) {
    threadgroup ulong clear[213];  // 1..196: grid, 197..212: approaches
    for (uint k = slot; k < 213; k += 32) clear[k] = 0;
    threadgroup_barrier(mem_flags::mem_threadgroup);

    for (uint i = 0; i < count; ++i) {
        Slot s = requests[i * 32 + slot];
        ulong ready = clear[s.resource];
        ulong required = slot == 0 ? max(s.front, ready) : ready - min(s.front, ready);
        ulong entry = latest(required);
        if (slot == 0) arrivals[i] = entry;
        // The host collapses repeat visits to the first front and final
        // rear offsets, so each active slot owns a unique resource.
        if (s.resource != 0) clear[s.resource] = max(ready, entry + s.rear);
        threadgroup_barrier(mem_flags::mem_threadgroup);
    }
}
