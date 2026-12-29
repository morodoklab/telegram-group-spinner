import pytest

from group_spinner.groups import SIZE_MISSING, check_size, make_groups, parse_size


@pytest.mark.parametrize(
    "count, size, expected",
    [(23, 5, [5, 5, 5, 4, 4]), (20, 5, [5, 5, 5, 5]), (6, 5, [3, 3]), (3, 2, [2, 1])],
)
def test_split_table(count, size, expected):
    assert [len(group) for group in make_groups(list(range(count)), size)] == expected


def test_every_valid_split_is_complete_and_even():
    for count in range(3, 60):
        students = list(range(count))
        for size in range(2, count):
            groups = make_groups(students, size)
            sizes = [len(group) for group in groups]
            assert sorted(s for group in groups for s in group) == students
            assert max(sizes) <= size
            assert max(sizes) - min(sizes) <= 1


def test_input_list_is_unchanged():
    students = list(range(23))
    make_groups(students, 5)
    assert students == list(range(23))


def test_split_is_random():
    assert len({str(make_groups(list(range(20)), 5)) for _ in range(20)}) > 1


@pytest.mark.parametrize(
    "text, size",
    [("5", 5), (" 5 ", 5), ("-1", -1), ("", None), ("five", None), ("2.5", None), ("5 6", None)],
)
def test_parse_size(text, size):
    assert parse_size(text) == size


@pytest.mark.parametrize(
    "size, count, message",
    [
        (None, 0, SIZE_MISSING),
        (1, 0, "Group size must be at least 2."),
        (2, 2, "Only 2 taking part so far. At least 3 students are needed to make groups."),
        (5, 5, "Not possible: only 5 students are taking part, so I can't make groups of 5. "
               "Try a size from 2 to 4."),
        (10, 5, "Not possible: only 5 students are taking part, so I can't make groups of 10. "
                "Try a size from 2 to 4."),
        (4, 5, None),
        (2, 3, None),
    ],
)
def test_check_size(size, count, message):
    assert check_size(size, count) == message
