#pragma once

#include <cstdint>
#include <string>

namespace issue_tracker {

enum class IssueStatus {
    open,
    closed,
};

enum class IssuePriority {
    low,
    medium,
    high,
};

struct Issue {
    uint64_t id = 0;
    std::string title;
    std::string description;
    IssueStatus status = IssueStatus::open;
    IssuePriority priority = IssuePriority::medium;
};

const char * to_string(IssueStatus status);
const char * to_string(IssuePriority priority);
IssuePriority parse_priority(const std::string & value);

}
