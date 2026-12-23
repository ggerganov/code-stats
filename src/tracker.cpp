#include "issue_tracker/tracker.h"

#include <algorithm>
#include <fstream>
#include <iomanip>
#include <stdexcept>

namespace issue_tracker {

Tracker::Tracker(std::filesystem::path storage) : storage_(std::move(storage)) {
    load();
}

uint64_t Tracker::add_issue(std::string title, std::string description) {
    if (title.empty()) {
        throw std::invalid_argument("issue title must not be empty");
    }
    const uint64_t id = issues_.empty() ? 1 : issues_.back().id + 1;
    issues_.push_back({id, std::move(title), std::move(description), IssueStatus::open});
    return id;
}

void Tracker::close_issue(uint64_t id) {
    const auto found = std::find_if(issues_.begin(), issues_.end(), [id](const Issue & issue) {
        return issue.id == id;
    });
    if (found == issues_.end()) {
        throw std::out_of_range("issue not found: " + std::to_string(id));
    }
    found->status = IssueStatus::closed;
}

Issue Tracker::get_issue(uint64_t id) const {
    const auto found = std::find_if(issues_.begin(), issues_.end(), [id](const Issue & issue) {
        return issue.id == id;
    });
    if (found == issues_.end()) {
        throw std::out_of_range("issue not found: " + std::to_string(id));
    }
    return *found;
}

std::vector<Issue> Tracker::list_issues() const {
    return issues_;
}

void Tracker::load() {
    if (!std::filesystem::exists(storage_)) {
        return;
    }
    std::ifstream input(storage_);
    if (!input) {
        throw std::runtime_error("cannot open issue database: " + storage_.string());
    }
    uint64_t id = 0;
    std::string status;
    std::string title;
    std::string description;
    while (input >> id >> status >> std::quoted(title) >> std::quoted(description)) {
        if (status == "open") {
            issues_.push_back({id, title, description, IssueStatus::open});
        } else if (status == "closed") {
            issues_.push_back({id, title, description, IssueStatus::closed});
        } else {
            throw std::runtime_error("invalid issue status in database");
        }
    }
    if (!input.eof()) {
        throw std::runtime_error("invalid issue database: " + storage_.string());
    }
}

void Tracker::save() const {
    if (!storage_.parent_path().empty()) {
        std::filesystem::create_directories(storage_.parent_path());
    }
    std::ofstream output(storage_, std::ios::trunc);
    if (!output) {
        throw std::runtime_error("cannot write issue database: " + storage_.string());
    }
    for (const Issue & issue : issues_) {
        output << issue.id << ' ' << to_string(issue.status) << ' '
               << std::quoted(issue.title) << ' ' << std::quoted(issue.description) << '\n';
    }
    if (!output) {
        throw std::runtime_error("failed to write issue database: " + storage_.string());
    }
}

}
