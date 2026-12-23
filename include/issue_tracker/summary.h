#pragma once

#include "issue_tracker/issue.h"

#include <iosfwd>
#include <vector>

namespace issue_tracker {

struct IssueSummary {
    uint64_t open = 0;
    uint64_t closed = 0;
    uint64_t low = 0;
    uint64_t medium = 0;
    uint64_t high = 0;
};

IssueSummary make_summary(const std::vector<Issue> & issues);
void print_summary(const IssueSummary & summary, std::ostream & output);

}
