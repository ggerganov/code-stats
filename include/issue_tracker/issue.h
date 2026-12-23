#pragma once

#include <cstdint>
#include <string>

namespace issue_tracker {

enum class IssueStatus {
    open,
    closed,
};

struct Issue {
    uint64_t id = 0;
    std::string title;
    std::string description;
    IssueStatus status = IssueStatus::open;
};

const char * to_string(IssueStatus status);

}
