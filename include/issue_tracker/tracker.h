#pragma once

#include "issue_tracker/issue.h"

#include <filesystem>
#include <vector>

namespace issue_tracker {

class Tracker {
public:
    explicit Tracker(std::filesystem::path storage);

    uint64_t add_issue(std::string title, std::string description);
    void close_issue(uint64_t id);
    void reopen_issue(uint64_t id);
    void set_priority(uint64_t id, IssuePriority priority);
    Issue get_issue(uint64_t id) const;
    std::vector<Issue> list_issues() const;
    std::vector<Issue> search_issues(const std::string & query) const;
    void save() const;

private:
    Issue & find_issue(uint64_t id);
    const Issue & find_issue(uint64_t id) const;
    void load();

    std::filesystem::path storage_;
    std::vector<Issue> issues_;
};

}
