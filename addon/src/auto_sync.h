// SPDX-License-Identifier: LGPL-2.1-or-later
#pragma once
#include <cstdint>

namespace fcitx::rime {
// Monotonic deadlines: no catch-up bursts after sleep or a failed request.
class AutoSyncSchedule {
public:
    void configure(unsigned minutes, uint64_t now) {
        if (minutes > 10080) minutes = 0;
        if (minutes == minutes_) return;
        minutes_ = minutes;
        completed(now);
    }
    bool due(uint64_t now) const { return minutes_ && now >= next_; }
    void completed(uint64_t now) {
        next_ = minutes_ ? now + uint64_t(minutes_) * 60000000 : 0;
    }
private:
    unsigned minutes_ = 0;
    uint64_t next_ = 0;
};
}
