from collections.abc import Hashable, Iterable


def find_groups[T: Hashable](items: Iterable[T], links: Iterable[tuple[T, T]]) -> list[list[T]]:
    """Items joined by links, directly or through others. An item with no link is a group of one. Keeps item order."""
    leader = {item: item for item in items}

    def find_leader(item: T) -> T:
        while leader[item] != item:
            leader[item] = leader[leader[item]]  # shortcut for the next lookup
            item = leader[item]
        return item

    for a, b in links:
        leader[find_leader(a)] = find_leader(b)

    groups: dict[T, list[T]] = {}
    for item in leader:
        groups.setdefault(find_leader(item), []).append(item)
    return list(groups.values())
