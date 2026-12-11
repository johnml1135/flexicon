#
#   affix_process_spec.py
#
#   Module: Spec types for AllomorphOperations.CreateAffixProcess /
#           SetAffixProcess / GetAffixProcess.
#
#           Inert dataclasses describing the input parts and output
#           actions of a MoAffixProcess (reduplication, infixation,
#           truncation, mutation). The operations translate them into
#           LCM objects.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
Spec types for ``MoAffixProcess`` allomorphs.

An affix process has an *input* (``InputOS``): an ordered list of parts, each
matched against the stem, and an *output* (``OutputOS``): an ordered list of
actions that build the surface form. HermitCrab calls the input parts
"MorphologicalInput" pattern parts and the output actions "MorphologicalOutput"
parts.

Input parts (reuse the pattern elements of ``WireRule``)::

    Seg(phoneme) | NC(natural_class) | Boundary("+")  one context
    [Seg(..), NC(..), ...]                              a sequence of contexts
    AnyPart()                                           matches any material
    IterationPart(Seg(..), minimum=0, maximum=1)                 a repeated context

Output actions (``index`` counts input parts from 0)::

    CopyInput(0)                       copy input part 0
    InsertPhones([ph_a, Boundary("+")]) insert phonemes / boundary markers
    InsertNC(natural_class)            insert the class's (single) member
    ModifyInput(0, feature_nc)         copy part 0, changing it to a
                                       feature-based natural class

A reduplicating prefix is input ``[AnyPart()]`` output
``[CopyInput(0), InsertPhones([a]), CopyInput(0)]``.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AnyPart:
    """An input part that matches any material (``IPhVariable``)."""


@dataclass(frozen=True)
class IterationPart:
    """An input part repeating one context (``IPhIterationContext``).

    Args:
        element: A ``Seg``, ``NC`` or ``Boundary`` pattern element.
        minimum: Fewest repetitions.
        maximum: Most repetitions; ``-1`` is unbounded.
    """
    element: object
    minimum: int = 0
    maximum: int = -1


@dataclass(frozen=True)
class CopyInput:
    """Output action: copy input part ``index`` (``IMoCopyFromInput``)."""
    index: object


@dataclass(frozen=True)
class InsertPhones:
    """Output action: insert phonemes / boundary markers (``IMoInsertPhones``).

    Args:
        items: Each an ``IPhPhoneme`` (object, HVO or wrapper) or a
            ``Boundary`` element naming a boundary marker.
    """
    items: tuple = ()


@dataclass(frozen=True)
class InsertNC:
    """Output action: insert a natural class's member (``IMoInsertNC``)."""
    natural_class: object


@dataclass(frozen=True)
class ModifyInput:
    """Output action: copy input part ``index``, then modify it to the
    feature values of a feature-based natural class (``IMoModifyFromInput``).
    """
    index: object
    natural_class: object


__all__ = ["AnyPart", "IterationPart", "CopyInput", "InsertPhones", "InsertNC",
           "ModifyInput"]
