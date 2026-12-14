"""Engine schema: entities, input fields, reference fields and calculated fields."""

from __future__ import annotations

from dataclasses import dataclass, field

from .units import parse_unit


@dataclass
class FieldSpec:
    name: str
    unit: str = ""
    kind: str = "input"      # input | ref | calc | text
    target: str = ""         # for ref: target entity
    label: str = ""
    choices: tuple[str, ...] = ()  # for text: the allowed values, offered as a list

    @property
    def u(self):
        return parse_unit(self.unit)


@dataclass
class EntitySpec:
    name: str
    singleton: bool = False
    fields: dict[str, FieldSpec] = field(default_factory=dict)

    def input(self, name: str, unit: str = "", label: str = "") -> EntitySpec:
        self.fields[name] = FieldSpec(name, unit, "input", label=label)
        return self

    def ref(self, name: str, target: str, label: str = "") -> EntitySpec:
        self.fields[name] = FieldSpec(name, "", "ref", target, label)
        return self

    def text(self, name: str, label: str = "", choices: tuple[str, ...] = ()) -> EntitySpec:
        self.fields[name] = FieldSpec(name, "", "text", label=label, choices=tuple(choices))
        return self


class Schema:
    def __init__(self) -> None:
        self.entities: dict[str, EntitySpec] = {}

    def entity(self, name: str, singleton: bool = False) -> EntitySpec:
        e = EntitySpec(name, singleton)
        self.entities[name] = e
        return e

    def __getitem__(self, name: str) -> EntitySpec:
        return self.entities[name]
