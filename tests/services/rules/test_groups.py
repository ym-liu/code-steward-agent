from app.services.rules.groups import find_groups


def test_items_linked_through_others_share_a_group():
    groups = find_groups("abcde", [("a", "b"), ("c", "b"), ("d", "e")])

    assert sorted(sorted(group) for group in groups) == [["a", "b", "c"], ["d", "e"]]


def test_items_without_links_are_groups_of_one():
    assert find_groups([1, 2], []) == [[1], [2]]
