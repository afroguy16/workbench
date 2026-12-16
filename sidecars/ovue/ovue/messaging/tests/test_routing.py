import unittest

from ovue.registry.identity import Registry
from ovue.messaging.models import Exclusions, Route
from ovue.messaging.routing import parse_route, select_targets

DEV, PO = "role-dev", "role-po"
PROJ_A, PROJ_B = "proj-a", "proj-b"

AGENTS = [
    {"name": "One", "conversation_id": "conv-1", "role_id": DEV, "project_id": PROJ_A},
    {"name": "Two", "conversation_id": "conv-2", "role_id": DEV, "project_id": PROJ_A},
    {"name": "Three", "conversation_id": "conv-3", "role_id": PO, "project_id": PROJ_A},
    {"name": "Four", "conversation_id": "conv-4", "role_id": DEV, "project_id": PROJ_B},
]

REGISTRY = Registry(
    agents=AGENTS,
    agent_handles={"one": "conv-1", "two": "conv-2", "three": "conv-3", "four": "conv-4"},
    role_handles={"dev": DEV, "po": PO},
    project_handles={"a": PROJ_A, "b": PROJ_B},
)


def names(targets):
    return sorted(t["name"] for t in targets)


class ParseRouteTests(unittest.TestCase):
    def test_missing_or_blank_means_new_conversation(self):
        self.assertIsNone(parse_route(None, REGISTRY))
        self.assertIsNone(parse_route("  ", REGISTRY))

    def test_handle_string_is_a_direct_route(self):
        route = parse_route("@two", REGISTRY)
        self.assertEqual(route.conversations, ("conv-2",))
        self.assertTrue(route.is_direct)

    def test_raw_id_passes_through(self):
        self.assertEqual(parse_route("conv-9", REGISTRY).conversations, ("conv-9",))

    def test_unknown_handle_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_route("@nobody", REGISTRY)

    def test_object_needs_a_selector(self):
        with self.assertRaises(ValueError):
            parse_route({"exclude": {"roles": ["@po"]}}, REGISTRY)

    def test_roles_route_is_not_direct(self):
        self.assertFalse(parse_route({"roles": ["@dev"]}, REGISTRY).is_direct)

    def test_exclude_must_be_an_object(self):
        with self.assertRaises(ValueError):
            parse_route({"roles": ["@dev"], "exclude": ["@one"]}, REGISTRY)


class SelectTargetsTests(unittest.TestCase):
    def test_role_selects_every_agent_with_it(self):
        route = parse_route({"roles": ["@dev"]}, REGISTRY)
        self.assertEqual(names(select_targets(route, REGISTRY)), ["Four", "One", "Two"])

    def test_role_and_project_narrow_together(self):
        route = parse_route({"roles": ["@dev"], "projects": ["@a"]}, REGISTRY)
        self.assertEqual(names(select_targets(route, REGISTRY)), ["One", "Two"])

    def test_exclude_conversation(self):
        route = parse_route({"roles": ["@dev"], "projects": ["@a"],
                             "exclude": {"conversations": ["@two"]}}, REGISTRY)
        self.assertEqual(names(select_targets(route, REGISTRY)), ["One"])

    def test_exclude_role_and_project(self):
        route = parse_route({"projects": ["@a", "@b"],
                             "exclude": {"roles": ["@po"], "projects": ["@b"]}}, REGISTRY)
        self.assertEqual(names(select_targets(route, REGISTRY)), ["One", "Two"])

    def test_sender_is_never_a_target(self):
        route = parse_route({"roles": ["@dev"], "projects": ["@a"]}, REGISTRY)
        self.assertEqual(names(select_targets(route, REGISTRY, sender="conv-1")), ["Two"])

    def test_unlisted_conversation_is_still_targeted(self):
        route = parse_route("conv-9", REGISTRY)
        self.assertEqual(select_targets(route, REGISTRY), [{"conversation_id": "conv-9"}])

    def test_named_conversation_joins_role_matches_without_duplicates(self):
        route = Route(conversations=("conv-1", "conv-3"), roles=(DEV,), projects=(PROJ_A,))
        self.assertEqual(names(select_targets(route, REGISTRY)), ["One", "Three", "Two"])

    def test_nothing_matches(self):
        route = Route(roles=(PO,), projects=(PROJ_B,), exclude=Exclusions())
        self.assertEqual(select_targets(route, REGISTRY), [])


if __name__ == "__main__":
    unittest.main()
