#include "issue_tracker/tracker.h"

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>

namespace issue_tracker {

namespace {

std::string lowercase(std::string text) {
    std::transform(text.begin(), text.end(), text.begin(), [](unsigned char character) {
        return static_cast<char>(std::tolower(character));
    });
    return text;
}

}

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

Issue & Tracker::find_issue(uint64_t id) {
    const auto found = std::find_if(issues_.begin(), issues_.end(), [id](const Issue & issue) {
        return issue.id == id;
    });
    if (found == issues_.end()) {
        throw std::out_of_range("issue not found: " + std::to_string(id));
    }
    return *found;
}

const Issue & Tracker::find_issue(uint64_t id) const {
    const auto found = std::find_if(issues_.begin(), issues_.end(), [id](const Issue & issue) {
        return issue.id == id;
    });
    if (found == issues_.end()) {
        throw std::out_of_range("issue not found: " + std::to_string(id));
    }
    return *found;
}

void Tracker::close_issue(uint64_t id) {
    find_issue(id).status = IssueStatus::closed;
}

void Tracker::reopen_issue(uint64_t id) {
    find_issue(id).status = IssueStatus::open;
}

void Tracker::set_priority(uint64_t id, IssuePriority priority) {
    find_issue(id).priority = priority;
}

Issue Tracker::get_issue(uint64_t id) const {
    return find_issue(id);
}

std::vector<Issue> Tracker::list_issues() const {
    return issues_;
}

std::vector<Issue> Tracker::search_issues(const std::string & query) const {
    const std::string needle = lowercase(query);
    std::vector<Issue> matches;
    if (needle.empty()) {
        return matches;
    }
    for (const Issue & issue : issues_) {
        if (lowercase(issue.title).find(needle) != std::string::npos ||
            lowercase(issue.description).find(needle) != std::string::npos) {
            matches.push_back(issue);
        }
    }
    return matches;
}

void Tracker::load() {
    if (!std::filesystem::exists(storage_)) {
        return;
    }
    std::ifstream input(storage_);
    if (!input) {
        throw std::runtime_error("cannot open issue database: " + storage_.string());
    }
    std::string line;
    while (std::getline(input, line)) {
        if (line.empty()) {
            continue;
        }
        std::istringstream row(line);
        uint64_t id = 0;
        std::string status;
        row >> id >> status;
        IssueStatus issue_status = IssueStatus::open;
        if (status == "closed") {
            issue_status = IssueStatus::closed;
        } else if (status != "open") {
            throw std::runtime_error("invalid issue status in database");
        }
        row >> std::ws;
        IssuePriority priority = IssuePriority::medium;
        std::string title;
        std::string description;
        if (row.peek() == '"') {
            row >> std::quoted(title) >> std::quoted(description);
        } else {
            std::string priority_text;
            row >> priority_text;
            priority = parse_priority(priority_text);
            row >> std::quoted(title) >> std::quoted(description);
        }
        row >> std::ws;
        if (row.fail() || !row.eof()) {
            throw std::runtime_error("invalid issue database row");
        }
        issues_.push_back({id, title, description, issue_status, priority});
    }
    if (input.bad()) {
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
               << to_string(issue.priority) << ' '
               << std::quoted(issue.title) << ' ' << std::quoted(issue.description) << '\n';
    }
    if (!output) {
        throw std::runtime_error("failed to write issue database: " + storage_.string());
    }
}

}
