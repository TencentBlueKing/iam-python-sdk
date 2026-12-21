# -*- coding: utf-8 -*-
"""Regression coverage for unavailable attributes in SDK evaluation and rendering."""

import pytest

from iam import Action, AnyOperator, DictObject, IAM, ObjectSet, Request, Resource, Subject
from iam.eval.operators import BINARY_OPERATORS


FIELD = "workflow.dynamic_attr.ticket.creator_dept"
ATTRIBUTE = "dynamic_attr.ticket.creator_dept"
POLICY_VALUES = {
    "eq": "101",
    "not_eq": "101",
    "in": ["101"],
    "not_in": ["101"],
    "contains": "101",
    "not_contains": "101",
    "starts_with": "1",
    "not_starts_with": "1",
    "ends_with": "1",
    "not_ends_with": "1",
    "string_contains": "1",
    "lt": 1,
    "lte": 1,
    "gt": 1,
    "gte": 1,
}


class PlainObject(object):
    pass


def make_objects(kind):
    objects = ObjectSet()
    if kind == "dict":
        objects.add_object("workflow", {})
    elif kind == "object":
        objects.add_object("workflow", PlainObject())
    elif kind == "dict_object":
        objects.add_object("workflow", DictObject({}))
    elif kind == "null":
        objects.add_object("workflow", {ATTRIBUTE: None})
    elif kind == "null_object":
        objects.add_object("workflow", None)
    return objects


@pytest.mark.parametrize("kind", ["dict", "object", "dict_object", "null", "null_object", "absent"])
@pytest.mark.parametrize("op", sorted(POLICY_VALUES))
def test_unavailable_attribute_is_non_matching(op, kind):
    objects = make_objects(kind)
    operator = BINARY_OPERATORS[op](FIELD, POLICY_VALUES[op])
    assert objects.get(FIELD) is None
    assert "None" in operator.render(objects)
    assert operator.eval(objects) is False


@pytest.mark.parametrize("op,value", [("eq", None), ("in", [None]), ("not_eq", "101"), ("not_in", ["101"])])
def test_null_cannot_grant_access(op, value):
    assert BINARY_OPERATORS[op](FIELD, value).eval(make_objects("null")) is False


@pytest.mark.parametrize("op", ["string_contains", "starts_with", "ends_with", "gt"])
def test_null_array_elements_do_not_abort_matching(op):
    objects = ObjectSet()
    value, policy = ("101", "1") if op != "gt" else (2, 1)
    objects.add_object("workflow", {ATTRIBUTE: [None, value]})
    assert BINARY_OPERATORS[op](FIELD, policy).eval(objects) is True
    objects.add_object("workflow", {ATTRIBUTE: [None]})
    assert BINARY_OPERATORS[op](FIELD, policy).eval(objects) is False


@pytest.mark.parametrize("op", ["not_eq", "not_in", "not_starts_with", "not_ends_with"])
def test_null_array_elements_do_not_satisfy_negative_conditions(op):
    objects = ObjectSet()
    objects.add_object("workflow", {ATTRIBUTE: [None, "other"]})
    assert BINARY_OPERATORS[op](FIELD, POLICY_VALUES[op]).eval(objects) is False


@pytest.mark.parametrize("value", [False, 0, "", [], ()])
def test_existing_falsy_values_are_preserved(value):
    objects = ObjectSet()
    objects.add_object("workflow", {ATTRIBUTE: value})
    assert objects.get(FIELD) == value
    if not isinstance(value, (list, tuple)):
        assert BINARY_OPERATORS["eq"](FIELD, value).eval(objects) is True


def test_any_does_not_need_attribute_lookup():
    class NoLookup(object):
        def get(self, key):
            raise AssertionError("any must not look up resource attributes")

    assert AnyOperator("", "").eval(NoLookup()) is True


@pytest.mark.parametrize("missing_first", [True, False])
@pytest.mark.parametrize("op,expected", [("OR", True), ("AND", False)])
def test_sdk_render_and_logical_evaluation(op, expected, missing_first):
    missing = {"op": "string_contains", "field": FIELD, "value": "101"}
    matched = {"op": "eq", "field": "workflow.id", "value": "ticket-1"}
    content = [missing, matched] if missing_first else [matched, missing]
    objects = ObjectSet()
    objects.add_object("workflow", {"id": "ticket-1"})
    sdk = IAM("app", "secret", "http://example.invalid")
    # _eval_policy also renders every branch before eval, even with DEBUG disabled.
    assert sdk._eval_policy({"op": op, "content": content}, objects) is expected


def test_is_allowed_preserves_or_matching_after_missing_attribute(monkeypatch):
    policy = {"op": "OR", "content": [
        {"op": "string_contains", "field": FIELD, "value": "101"},
        {"op": "eq", "field": "workflow.id", "value": "ticket-1"},
    ]}
    monkeypatch.setattr(IAM, "_do_policy_query", lambda self, request: policy)
    sdk = IAM("app", "secret", "http://example.invalid")
    resource = Resource("system", "workflow", "ticket-1", {})
    request = Request("system", Subject("user", "tester"), Action("read"), [resource], {})
    assert sdk.is_allowed(request) is True


def test_real_attribute_getter_errors_are_not_silenced():
    class BrokenObject(object):
        @property
        def value(self):
            raise RuntimeError("broken getter")

    objects = ObjectSet()
    objects.add_object("workflow", BrokenObject())
    with pytest.raises(RuntimeError, match="broken getter"):
        objects.get("workflow.value")
