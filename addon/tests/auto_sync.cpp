// SPDX-License-Identifier: LGPL-2.1-or-later
#include "auto_sync.h"
#include <cassert>
#include <iostream>
using fcitx::rime::AutoSyncSchedule;
int main() {
    constexpr uint64_t minute = 60000000;
    AutoSyncSchedule schedule;
    assert(!schedule.due(100 * minute));
    schedule.configure(2, minute);
    assert(!schedule.due(3 * minute - 1));
    assert(schedule.due(3 * minute));
    // Polling an unchanged config and deferring for typing do not lose the due task.
    schedule.configure(2, 4 * minute);
    assert(schedule.due(4 * minute));
    // Completion, cancellation and failures all wait a full interval.
    schedule.completed(4 * minute);
    assert(!schedule.due(6 * minute - 1));
    assert(schedule.due(6 * minute));
    schedule.configure(1, 6 * minute);
    assert(!schedule.due(7 * minute - 1));
    assert(schedule.due(7 * minute));
    // Resume after sleep runs once, never replays the missed intervals.
    assert(schedule.due(500 * minute));
    schedule.completed(500 * minute);
    assert(!schedule.due(500 * minute));
    schedule.configure(0, 501 * minute);
    assert(!schedule.due(1000 * minute));
    schedule.configure(10080, 0);
    assert(schedule.due(10080 * minute));
    schedule.configure(10081, 0);
    assert(!schedule.due(20000 * minute));
    std::cout << "PASS: automatic sync deadlines, deferral, retries, changes, disable and resume\n";
}
