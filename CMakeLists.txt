cmake_minimum_required(VERSION 3.16)
project(code_stats_issue_tracker LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(issue_tracker
    src/exporter.cpp
    src/issue.cpp
    src/summary.cpp
    src/tracker.cpp
)
target_include_directories(issue_tracker PUBLIC include)

add_executable(issue-tracker src/main.cpp)
target_link_libraries(issue-tracker PRIVATE issue_tracker)

include(CTest)
if(BUILD_TESTING)
    add_executable(tracker-tests tests/tracker_test.cpp)
    target_link_libraries(tracker-tests PRIVATE issue_tracker)
    add_test(NAME tracker-tests COMMAND tracker-tests)
endif()
