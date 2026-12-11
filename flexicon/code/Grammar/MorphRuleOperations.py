#
#   MorphRuleOperations.py
#
#   Class: MorphRuleOperations
#          Morphological rule operations for FieldWorks Language Explorer
#          projects via SIL Language and Culture Model (LCM) API.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2025
#
#   Morphological rules in the LCM data model are distributed across
#   several locations:
#
#   - Compound rules (MoEndoCompound, MoExoCompound):
#     Owned by MoMorphData.CompoundRulesOS
#
#   - Inflectional affix templates (MoInflAffixTemplate):
#     Owned by PartOfSpeech.AffixTemplatesOS (per POS in hierarchy)
#
#   - Ad hoc co-prohibitions (MoAdhocProhib subclasses):
#     Owned by MoMorphData.AdhocCoProhibitionsOC
#     (Separate API — different property interface from rules/templates)
#
#   - Affix processes (MoAffixProcess):
#     Owned by LexEntry as allomorphs (LexemeFormOA/AlternateFormsOS),
#     managed through AllomorphOperations, not this class.
#

# Import BaseOperations parent class
from ..Shared.collection_membership import Members
from ..BaseOperations import BaseOperations, OperationsMethod, wrap_enumerable

# Import wrapper classes
from .affix_template import AffixTemplate
from .affix_template_collection import AffixTemplateCollection
from .compound_rule import CompoundRule
from .compound_rule_collection import CompoundRuleCollection

import logging

# Import FLEx LCM types
from SIL.LCModel import (
    IMoEndoCompoundFactory,
    IMoExoCompoundFactory,
    IMoStemMsaFactory,
    IMoAffixAllomorphFactory,
    ILexEntryFactory,
    IMoInflAffixTemplateFactory,
    IMoAdhocProhibGrFactory,
    IMoMorphAdhocProhibFactory,
    IMoAlloAdhocProhibFactory,
    IPartOfSpeech,  # kept for liblcm contract scan
)
from SIL.LCModel.Core.KernelInterfaces import ITsString
from SIL.LCModel.Core.Text import TsStringUtils

# Import flexlibs exceptions
from ..FLExProject import (
    FP_NullParameterError,  # noqa: F401  -- raised by _ValidateParam
    FP_ParameterError,
    FP_ReadOnlyError,  # noqa: F401  -- raised by _EnsureWriteEnabled
)
from ..Shared.morph_type_utils import find_morph_type
from ..Shared.object_resolution import concrete

logger = logging.getLogger(__name__)

class _Clear:
    """Sentinel type: pass ``CLEAR`` to remove a single-valued reference."""

    def __repr__(self):
        return "CLEAR"


#: Pass as a value to clear it (``None`` means "leave unchanged").
CLEAR = _Clear()

# The three MSAs of a compound rule, by the name callers use. "result" is
# MoEndoCompound.OverridingMsaOA or MoExoCompound.ToMsaOA (what HCLoader
# reads as the output category: HCLoader.cs 1923-1924 and 1981-1984).
_COMPOUND_MSA_SIDES = ("left", "right", "result")

# IMoInflAffixTemplate reference sequences. clr reflection on
# ILcmReferenceSequence<IMoInflAffixSlot> (SIL.LCModel 11.0.0) shows
# IList.Insert(Int32, T) and ICollection.Add(T). There is no InsertAt.
_AFFIX_TEMPLATE_SLOT_SIDES = {
    "prefix": "PrefixSlotsRS",
    "suffix": "SuffixSlotsRS",
    "proclitic": "ProcliticSlotsRS",
    "enclitic": "EncliticSlotsRS",
}


# What a rule_or_hvo may be: a compound rule, an inflectional affix
# template, or an ad hoc co-prohibition (each a base class in the model).
_RULE_CLASSES = ("MoCompoundRule", "MoInflAffixTemplate", "MoAdhocProhib")


class MorphRuleOperations(BaseOperations):
    """
    Operations for managing morphological rules in a FieldWorks project.

    Morphological rules are distributed across the LCM data model:

    - **Compound rules** (MoMorphData.CompoundRulesOS): Define compound word
      formation patterns (endocentric and exocentric).
    - **Affix templates** (PartOfSpeech.AffixTemplatesOS): Define inflectional
      affix template morphology per part of speech.
    - **Ad hoc co-prohibitions** (MoMorphData.AdhocCoProhibitionsOC): Define
      morpheme co-occurrence restrictions (separate property interface).

    Usage::

        from flexicon import FLExProject, MorphRuleOperations

        project = FLExProject()
        project.OpenProject("my project", writeEnabled=True)

        ruleOps = MorphRuleOperations(project)

        # Get all compound rules
        for rule in ruleOps.GetAllCompoundRules():
            print(ruleOps.GetName(rule), rule.ClassName)

        # Get all affix templates across all parts of speech
        for template in ruleOps.GetAllAffixTemplates():
            print(ruleOps.GetName(template))

        # Get affix templates for a specific POS
        verb = posOps.Find("Verb")
        for template in ruleOps.GetAllAffixTemplatesForPOS(verb):
            print(ruleOps.GetName(template))

        # Create a compound rule
        rule = ruleOps.CreateCompoundRule("Noun-Noun Compound")

        # Create an affix template on a POS
        template = ruleOps.CreateAffixTemplate(verb, "Verb Inflection")

        project.CloseProject()
    """

    def __init__(self, project):
        """
        Initialize MorphRuleOperations with a FLExProject instance.

        Args:
            project: The FLExProject instance to operate on.
        """
        super().__init__(project)

    def _GetSequence(self, parent):
        """
        Return the appropriate rule sequence for reordering.

        Supports two parent types:
        - MoMorphData → CompoundRulesOS
        - PartOfSpeech → AffixTemplatesOS

        Ad hoc co-prohibitions are in an owning collection (OC),
        not an owning sequence (OS), so reordering does not apply.
        """
        if hasattr(parent, "CompoundRulesOS"):
            return parent.CompoundRulesOS
        elif hasattr(parent, "AffixTemplatesOS"):
            return parent.AffixTemplatesOS
        raise ValueError("Parent must be MoMorphData (for compound rules) or " "PartOfSpeech (for affix templates)")

    # ========== ENUMERATION ==========

    @wrap_enumerable
    @OperationsMethod
    def GetAll(self):
        """
        Get all compound rules and affix templates in the project.

        Yields items from CompoundRulesOS and AffixTemplatesOS. All yielded
        items support GetName, GetDescription, and GetStratum.

        Ad hoc co-prohibitions are NOT included (different property interface);
        use GetAllAdhocCoProhibitions() separately.

        Returns:
            EnumerableWrapper[CompoundRule | AffixTemplate]: Each item is a
                ``CompoundRule`` or ``AffixTemplate`` wrapper object (NOT a
                raw ``IMoCompoundRule``/``IMoInflAffixTemplate``), yielded
                from ``GetAllCompoundRules()`` then ``GetAllAffixTemplates()``.
                Items can be passed straight back into other
                MorphRuleOperations methods (e.g. ``GetName(item)``,
                ``Delete(item)``, ``SetStratum(item, ...)``) -- resolvers
                unwrap the wrapper internally (issue #449). A caller
                performing a direct pythonnet cast, e.g.
                ``IMoInflAffixTemplate(item)``, must use ``item.lcm_object``
                instead.

        Example:
            >>> ruleOps = MorphRuleOperations(project)
            >>> for rule in ruleOps.GetAll():
            ...     name = ruleOps.GetName(rule)
            ...     print(f"{name} ({rule.ClassName})")
            Noun-Noun Compound (MoEndoCompound)
            Verb Inflection (MoInflAffixTemplate)

        See Also:
            GetAllCompoundRules, GetAllAffixTemplates, GetAllAdhocCoProhibitions
        """
        yield from self.GetAllCompoundRules()
        yield from self.GetAllAffixTemplates()

    @OperationsMethod
    def GetAllCompoundRules(self):
        """
        Get all compound rules from MoMorphData.CompoundRulesOS.

        Returns:
            CompoundRuleCollection[CompoundRule]: Collection of CompoundRule wrapper objects
                (MoEndoCompound or MoExoCompound).

        Example:
            >>> rules = ruleOps.GetAllCompoundRules()
            >>> for rule in rules:
            ...     print(rule.name, rule.is_endo_compound)
            Noun-Noun True

        Notes:
            - Compound rules define patterns for compound word formation
            - MoEndoCompound: head is inside the compound
            - MoExoCompound: head is outside (e.g., exocentric compounds)
            - Returns empty collection if no morphological data defined
            - Returns CompoundRuleCollection (supports filtering and chaining)
            - Items can be passed straight back into other
              MorphRuleOperations methods -- resolvers unwrap the wrapper
              internally (issue #449). A direct pythonnet cast needs
              ``item.lcm_object``.

        See Also:
            CreateCompoundRule, GetAll, CompoundRuleCollection
        """
        morph_data = self.project.lp.MorphologicalDataOA
        if morph_data is not None:
            wrapped = [CompoundRule(rule) for rule in morph_data.CompoundRulesOS]
            return CompoundRuleCollection(wrapped)
        return CompoundRuleCollection()

    @OperationsMethod
    def GetAllAffixTemplates(self):
        """
        Get all inflectional affix templates from all parts of speech.

        Walks the entire POS hierarchy and returns templates from each POS
        as a smart collection with filtering capabilities.

        Returns:
            AffixTemplateCollection[AffixTemplate]: Collection of AffixTemplate wrapper objects
                from all parts of speech.

        Example:
            >>> templates = ruleOps.GetAllAffixTemplates()
            >>> verb_templates = templates.filter(name_contains='Verb')
            >>> prefix_templates = templates.with_prefix_slots()
            >>> for template in prefix_templates:
            ...     print(template.name, template.prefix_slot_count)

        Notes:
            - Affix templates are owned by PartOfSpeech, not MoMorphData
            - Each POS can have its own set of templates
            - Subcategories are included (full hierarchy walk)
            - Returns AffixTemplateCollection (supports filtering and chaining)
            - Use with_prefix_slots(), with_suffix_slots(), etc. for filtering
            - Items can be passed straight back into other
              MorphRuleOperations methods -- resolvers unwrap the wrapper
              internally (issue #449). A direct pythonnet cast needs
              ``item.lcm_object``.

        See Also:
            GetAllAffixTemplatesForPOS, CreateAffixTemplate, GetAll, AffixTemplateCollection
        """
        templates = []
        pos_list = self.project.lp.PartsOfSpeechOA
        if pos_list is not None:
            for raw in pos_list.PossibilitiesOS:
                pos = concrete(raw)
                templates.extend(self.__WalkPOSForTemplates(pos))
        wrapped = [AffixTemplate(t) for t in templates]
        return AffixTemplateCollection(wrapped)

    @OperationsMethod
    def GetAllAffixTemplatesForPOS(self, pos_or_hvo):
        """
        Get affix templates for a specific part of speech (non-recursive).

        Args:
            pos_or_hvo: The IPartOfSpeech object or HVO.

        Returns:
            AffixTemplateCollection[AffixTemplate]: Collection of AffixTemplate wrapper objects
                on the given POS.

        Raises:
            FP_NullParameterError: If pos_or_hvo is None.

        Example:
            >>> verb = posOps.Find("Verb")
            >>> templates = ruleOps.GetAllAffixTemplatesForPOS(verb)
            >>> prefix = templates.with_prefix_slots()
            >>> for template in prefix:
            ...     print(template.name)

        Notes:
            - Only returns templates directly owned by this POS
            - Does not include templates from sub-categories
            - Use GetAllAffixTemplates() to get templates from all POS
            - Returns AffixTemplateCollection (supports filtering and chaining)
            - Items can be passed straight back into other
              MorphRuleOperations methods -- resolvers unwrap the wrapper
              internally (issue #449). A direct pythonnet cast needs
              ``item.lcm_object``.

        See Also:
            GetAllAffixTemplates, CreateAffixTemplate, AffixTemplateCollection
        """
        self._ValidateParam(pos_or_hvo, "pos_or_hvo")

        pos = self._Resolve(pos_or_hvo, "PartOfSpeech")
        if hasattr(pos, "AffixTemplatesOS"):
            wrapped = [AffixTemplate(t) for t in pos.AffixTemplatesOS]
            return AffixTemplateCollection(wrapped)
        return AffixTemplateCollection()

    @wrap_enumerable
    @OperationsMethod
    def GetAllAdhocCoProhibitions(self):
        """
        Get all ad hoc co-occurrence prohibitions from MoMorphData.

        These have a different property interface from compound rules and
        affix templates (no Name/Description). Use rule.ClassName to
        determine the subtype: MoAdhocProhibGr, MoMorphAdhocProhib,
        or MoAlloAdhocProhib.

        Returns:
            EnumerableWrapper[IMoAdhocProhib]: Each co-occurrence prohibition.

        Example:
            >>> for prohib in ruleOps.GetAllAdhocCoProhibitions():
            ...     print(prohib.ClassName)

        Notes:
            - These are in an owning collection (OC), not a sequence (OS)
            - Reordering methods do not apply to co-prohibitions
            - Not included in GetAll() due to different property interface

        See Also:
            GetAll
        """
        morph_data = self.project.lp.MorphologicalDataOA
        if morph_data is not None:
            for prohib in morph_data.AdhocCoProhibitionsOC:
                yield prohib

    # ========== CREATION ==========

    @OperationsMethod
    def CreateCompoundRule(self, name, endocentric=True, description=None,
                           head_last=True, left_pos=None, right_pos=None,
                           result_pos=None, linker=None,
                           head_prod_restrictions=None,
                           nonhead_prod_restrictions=None):
        """
        Create a new compound rule in MoMorphData.CompoundRulesOS.

        The rule is created complete: its left, right and result MSAs
        (MoStemMsa) exist, because HermitCrab's loader dereferences all of
        them (HCLoader.LoadEndoCompoundingRule / LoadExoCompoundingRule,
        HCLoader.cs 1891-2049) and a rule without them cannot be loaded.

        Args:
            name (str): The name of the compound rule.
            endocentric (bool): If True (default), creates MoEndoCompound
                (the head is one of the two members; the result may override
                its category). If False, creates MoExoCompound (the result
                category is given by result_pos).
            description (str, optional): Optional description.
            head_last (bool): Endocentric only: True (default) if the head is
                the right-hand member, False if it is the left-hand one.
                Passing False for an exocentric rule raises.
            left_pos, right_pos, result_pos: Part of speech (object, HVO,
                GUID) required of the left member, the right member, and given
                to the compound (the overriding / "to" MSA). None leaves it
                unset.
            linker (str, optional): Linker form written between the members
                (``SetLinker``).
            head_prod_restrictions, nonhead_prod_restrictions: Exception
                features (production restrictions) required of the head and of
                the non-head member; see ``SetHeadProdRestrictions``.

        Returns:
            IMoCompoundRule: The newly created compound rule.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If name is None.
            FP_ParameterError: If name is empty, no morphological data, or an
                argument does not resolve. Nothing is created in that case.

        Example:
            >>> rule = ruleOps.CreateCompoundRule("Noun-Noun Compound",
            ...                                   left_pos=noun, right_pos=noun,
            ...                                   result_pos=noun, linker="o")
            >>> exo = ruleOps.CreateCompoundRule("Verb-Noun", endocentric=False,
            ...                                  left_pos=verb, right_pos=noun,
            ...                                  result_pos=adj)

        Notes:
            - MoEndoCompound: head is inside the compound
            - MoExoCompound: head is outside the compound
            - New rules are added at the end of CompoundRulesOS
            - Every argument is resolved before the unit of work opens, so a
              bad argument creates nothing

        See Also:
            CreateAffixTemplate, Delete, GetAllCompoundRules, SetCompoundMsa,
            SetLinker, SetHeadProdRestrictions
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(name, "name")

        if not name or not name.strip():
            raise FP_ParameterError("Name cannot be empty")

        morph_data = self.project.lp.MorphologicalDataOA
        if morph_data is None:
            raise FP_ParameterError("Project has no morphological data defined")

        if not endocentric and not head_last:
            raise FP_ParameterError(
                "head_last=False applies to endocentric rules only; an "
                "exocentric rule has no head among its members."
            )

        # Resolve everything before the bracket opens.
        pos = {
            "left": self.__PosFor(left_pos),
            "right": self.__PosFor(right_pos),
            "result": self.__PosFor(result_pos),
        }
        head_pr = self.__ProdRestrictionsFor(head_prod_restrictions)
        nonhead_pr = self.__ProdRestrictionsFor(nonhead_prod_restrictions)
        if linker:
            self.__LinkerMorphType()  # refuse before anything is created

        wsHandle = self.project.project.DefaultAnalWs

        if endocentric:
            factory = self.project.project.ServiceLocator.GetService(IMoEndoCompoundFactory)
        else:
            factory = self.project.project.ServiceLocator.GetService(IMoExoCompoundFactory)

        with self._TransactionCM(f"Create compound rule '{name}'"):
            new_rule = factory.Create()
            morph_data.CompoundRulesOS.Add(new_rule)

            mkstr_name = TsStringUtils.MakeString(name, wsHandle)
            new_rule.Name.set_String(wsHandle, mkstr_name)

            if description:
                mkstr_desc = TsStringUtils.MakeString(description, wsHandle)
                new_rule.Description.set_String(wsHandle, mkstr_desc)

            # Attach the owned MSAs (attach before property writes).
            for side in _COMPOUND_MSA_SIDES:
                self.__NewCompoundMsa(new_rule, side)
            if endocentric:
                new_rule.HeadLast = bool(head_last)
            for side, value in pos.items():
                if value is not None:
                    self.__MsaFor(new_rule, side).PartOfSpeechRA = value
            if head_pr is not None:
                self.__SetProdRestrictions(new_rule, "head", head_pr)
            if nonhead_pr is not None:
                self.__SetProdRestrictions(new_rule, "nonhead", nonhead_pr)
            if linker:
                self.__WriteLinker(new_rule, linker, None)

            return new_rule

    # ========== COMPOUND RULE AUTHORING ==========
    #
    # HCLoader reads, per compound rule (LoadEndoCompoundingRule 1891-1960,
    # LoadExoCompoundingRule 1971-2049, rule filter 254-263):
    #   Name, Disabled, HeadLast (endo), LeftMsaOA / RightMsaOA
    #   (PartOfSpeechRA, ProdRestrictRC), OverridingMsaOA (endo) or ToMsaOA
    #   (exo): PartOfSpeechRA and InflectionClassRA.
    # It does not read LinkerOA (it always inserts "+"), StratumRA, or any
    # MsFeaturesOA of a compound MSA. StratumRA and Disabled have setters
    # (SetStratum, SetDisabled); the linker is settable here because
    # FieldWorks stores it, not because HermitCrab uses it.

    @OperationsMethod
    def GetHeadLast(self, rule_or_hvo):
        """
        Return True if the head of an endocentric compound is its right-hand
        member, False if the left-hand one.

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.
            FP_ParameterError: If the rule is exocentric (no head member).

        See Also:
            SetHeadLast
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoEndoCompound")
        return bool(rule.HeadLast)

    @OperationsMethod
    def SetHeadLast(self, rule_or_hvo, head_last):
        """
        Set which member heads an endocentric compound.

        Args:
            rule_or_hvo: The MoEndoCompound (or HVO).
            head_last (bool): True: right-hand member is the head.

        Raises:
            FP_ReadOnlyError, FP_NullParameterError: as usual.
            FP_ParameterError: If the rule is exocentric.

        Notes:
            Production restrictions are stored per side (left / right); the
            head / non-head views (``GetHeadProdRestrictions``) follow this
            flag, as HCLoader does (HCLoader.cs 1897-1919).

        See Also:
            GetHeadLast
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(head_last, "head_last")
        rule = self._Resolve(rule_or_hvo, "MoEndoCompound")
        with self._TransactionCM("Set compound head side"):
            rule.HeadLast = bool(head_last)

    @OperationsMethod
    def GetCompoundMsa(self, rule_or_hvo, which):
        """
        Return one of a compound rule's MSAs (IMoStemMsa), or None if absent.

        Args:
            rule_or_hvo: The compound rule (or HVO).
            which (str): "left", "right", or "result" (the overriding MSA of
                an endocentric rule, the "to" MSA of an exocentric one).

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.
            FP_ParameterError: If which is not one of the three names.

        See Also:
            SetCompoundMsa, GetCompoundMsaInfo
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        return self.__MsaFor(rule, which)

    @OperationsMethod
    def GetCompoundMsaInfo(self, rule_or_hvo, which):
        """
        Read back one MSA of a compound rule.

        Returns:
            dict: ``{"part_of_speech": IPartOfSpeech or None,
            "inflection_class": IMoInflClass or None,
            "prod_restrictions": [ICmPossibility, ...]}``; all empty when the
            MSA does not exist.

        See Also:
            SetCompoundMsa
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        msa = self.__MsaFor(rule, which)
        if msa is None:
            return {"part_of_speech": None, "inflection_class": None,
                    "prod_restrictions": []}
        return {
            "part_of_speech": msa.PartOfSpeechRA,
            "inflection_class": msa.InflectionClassRA,
            "prod_restrictions": list(msa.ProdRestrictRC),
        }

    @OperationsMethod
    def SetCompoundMsa(self, rule_or_hvo, which, part_of_speech=None,
                       inflection_class=None, prod_restrictions=None):
        """
        Set the part of speech, inflection class and production restrictions
        of one MSA of a compound rule.

        Creates the MSA if the rule lacks it. Arguments left as None are
        unchanged; pass ``CLEAR`` to remove the part of speech or inflection
        class, or ``CLEAR`` / ``[]`` to clear the production restrictions.

        Args:
            rule_or_hvo: The compound rule (or HVO).
            which (str): "left", "right" or "result".
            part_of_speech: IPartOfSpeech, HVO or GUID.
            inflection_class: IMoInflClass, HVO or GUID. On the result MSA
                this becomes the compound's inflection-class MPR feature in
                HermitCrab (HCLoader.cs 1949-1950, 2010-2011, 2037-2038).
            prod_restrictions: Exception features (ICmPossibility, HVO, GUID or
                name) required of this member; see ``SetHeadProdRestrictions``
                for head / non-head addressing.

        Raises:
            FP_ReadOnlyError, FP_NullParameterError: as usual.
            FP_ParameterError: Unknown side, or an argument does not resolve.
                Nothing is written in that case.

        Example:
            >>> ruleOps.SetCompoundMsa(rule, "left", part_of_speech=noun)
            >>> ruleOps.SetCompoundMsa(rule, "result", inflection_class=cls1)

        See Also:
            GetCompoundMsaInfo, CreateCompoundRule
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        self.__CheckSide(rule, which)
        pos = self.__PosFor(part_of_speech)
        icl = self.__InflClassFor(inflection_class)
        prs = self.__ProdRestrictionsFor(prod_restrictions)
        with self._TransactionCM("Set compound rule MSA"):
            msa = self.__MsaFor(rule, which)
            if msa is None:
                msa = self.__NewCompoundMsa(rule, which)
            if part_of_speech is not None:
                msa.PartOfSpeechRA = pos
            if inflection_class is not None:
                msa.InflectionClassRA = icl
            if prs is not None:
                self.__ReplaceRC(msa.ProdRestrictRC, prs)

    @OperationsMethod
    def GetHeadProdRestrictions(self, rule_or_hvo):
        """
        Exception features required of the head member (ProdRestrictRC of the
        head-side MSA), as a list.

        For an endocentric rule the head side follows ``HeadLast``; for an
        exocentric rule the head is the right-hand member, as HCLoader treats
        it (HCLoader.cs 1987-1990).

        See Also:
            SetHeadProdRestrictions, GetNonHeadProdRestrictions
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        return self.__GetProdRestrictions(rule, "head")

    @OperationsMethod
    def GetNonHeadProdRestrictions(self, rule_or_hvo):
        """
        Exception features required of the non-head member.

        See Also:
            SetNonHeadProdRestrictions, GetHeadProdRestrictions
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        return self.__GetProdRestrictions(rule, "nonhead")

    @OperationsMethod
    def SetHeadProdRestrictions(self, rule_or_hvo, features):
        """
        Set the exception features (production restrictions) the head member
        must carry. These become HermitCrab's
        ``HeadProdRestrictionsMprFeatures`` (HCLoader.cs 1937, 2002).

        Args:
            rule_or_hvo: The compound rule (or HVO).
            features: List of exception features (ICmPossibility from
                ``MorphologicalDataOA.ProdRestrictOA``, HVO, GUID or name).
                ``[]`` clears. Replaces the existing set.

        Raises:
            FP_ReadOnlyError, FP_NullParameterError: as usual.
            FP_ParameterError: An item does not resolve to an exception
                feature of this project (including an inflection class: those
                are never production restrictions).

        Notes:
            Stored on the left or right MSA according to the head side; if you
            later change ``HeadLast`` the stored sets do not move.

        See Also:
            SetNonHeadProdRestrictions, GetHeadProdRestrictions,
            InflectionFeatures.ExceptionFeatureCreate
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(features, "features")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        items = self.__ProdRestrictionsFor(features)
        with self._TransactionCM("Set compound head production restrictions"):
            self.__SetProdRestrictions(rule, "head", items)

    @OperationsMethod
    def SetNonHeadProdRestrictions(self, rule_or_hvo, features):
        """
        Set the exception features the non-head member must carry
        (HermitCrab ``NonHeadProdRestrictionsMprFeatures``, HCLoader.cs 1938,
        2003). Same arguments and rules as ``SetHeadProdRestrictions``.

        See Also:
            SetHeadProdRestrictions, GetNonHeadProdRestrictions
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(features, "features")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        items = self.__ProdRestrictionsFor(features)
        with self._TransactionCM("Set compound non-head production restrictions"):
            self.__SetProdRestrictions(rule, "nonhead", items)

    @OperationsMethod
    def GetLinker(self, rule_or_hvo, wsHandle=None):
        """
        Return the linker form of a compound rule as a string, or None when
        the rule has no linker.

        Args:
            rule_or_hvo: The compound rule (or HVO).
            wsHandle: Writing system to read; defaults to the default
                vernacular writing system.

        See Also:
            SetLinker
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        linker = rule.LinkerOA
        if linker is None:
            return None
        ws = self.__VernWS(wsHandle)
        text = ITsString(linker.Form.get_String(ws)).Text
        return text if text else None

    @OperationsMethod
    def SetLinker(self, rule_or_hvo, form, wsHandle=None):
        """
        Set (or, with None / "", remove) the linker of a compound rule.

        The linker is stored as an owned MoAffixAllomorph (an IMoForm) whose
        Form is the linking text, in the default vernacular writing system.

        Args:
            rule_or_hvo: The compound rule (or HVO).
            form (str or None): Linker text, e.g. "o". None or "" removes it.
            wsHandle: Writing system for the text; default vernacular.

        Raises:
            FP_ReadOnlyError, FP_NullParameterError: as usual.

        Notes:
            HCLoader does not read LinkerOA: it always inserts the "+"
            boundary between members (HCLoader.cs 1956, 2017, 2044), so a
            linker has no effect on HermitCrab output today. It is written
            because FieldWorks stores it and other consumers (FLEx UI) show
            it.

            Workaround, not a FLEx-UI path: ``MoForm`` initialisation casts
            its owner to ``ILexEntry``, so a form cannot be created directly
            under a rule (InvalidCastException, live probe 2026-12-11). The
            linker is created under a throwaway ``LexEntry``, moved to
            ``rule.LinkerOA`` (ownership moves), and the entry is deleted in
            a ``finally``, all inside one unit of work. No cleaner LCM API
            was found (see CHANGELOG). The form's ``MorphTypeRA`` is set to
            "infixing interfix", the morph type FieldWorks defines for an
            element joining two parts; FieldWorks' own UI has no linker
            editor in this tree to copy, so that choice is unverified
            against a FLEx-authored compound.

        See Also:
            GetLinker
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        rule = self._Resolve(rule_or_hvo, "MoCompoundRule")
        with self._TransactionCM("Set compound rule linker"):
            if not form:
                if rule.LinkerOA is not None:
                    rule.LinkerOA = None
                return
            self.__WriteLinker(rule, form, wsHandle)

    @OperationsMethod
    def CreateAffixTemplate(self, pos_or_hvo, name, description=None):
        """
        Create a new inflectional affix template on a part of speech.

        Args:
            pos_or_hvo: The IPartOfSpeech object or HVO to own the template.
            name (str): The name of the template.
            description (str, optional): Optional description.

        Returns:
            IMoInflAffixTemplate: The newly created affix template.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If pos_or_hvo or name is None.
            FP_ParameterError: If name is empty.

        Example:
            >>> verb = posOps.Find("Verb")
            >>> template = ruleOps.CreateAffixTemplate(verb, "Verb Inflection")
            >>> print(ruleOps.GetName(template))
            Verb Inflection

        Notes:
            - Templates are owned by PartOfSpeech, not MoMorphData
            - New templates are added at the end of AffixTemplatesOS
            - Slot assignments are made with AddSlotToTemplate

        See Also:
            CreateCompoundRule, Delete, GetAllAffixTemplates, AddSlotToTemplate
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(pos_or_hvo, "pos_or_hvo")
        self._ValidateParam(name, "name")

        if not name or not name.strip():
            raise FP_ParameterError("Name cannot be empty")

        pos = self._Resolve(pos_or_hvo, "PartOfSpeech")
        wsHandle = self.project.project.DefaultAnalWs

        factory = self.project.project.ServiceLocator.GetService(IMoInflAffixTemplateFactory)

        with self._TransactionCM(f"Create affix template '{name}'"):
            new_template = factory.Create()

            pos.AffixTemplatesOS.Add(new_template)

            mkstr_name = TsStringUtils.MakeString(name, wsHandle)
            new_template.Name.set_String(wsHandle, mkstr_name)

            if description:
                mkstr_desc = TsStringUtils.MakeString(description, wsHandle)
                new_template.Description.set_String(wsHandle, mkstr_desc)

            return new_template

    @OperationsMethod
    def AddSlotToTemplate(self, template, slot, side, index=None):
        """
        Insert an affix slot into one side of an inflectional template.

        Access via FLExProject as ``project.MorphRules.AddSlotToTemplate``.
        The slot must already be in the template category's AllAffixSlots:
        that category's own slots, or a slot owned by an ancestor category
        (see ``project.POS.CreateAffixSlot``). The four sides are reference
        sequences, so this method does not create the slot.

        Args:
            template: The IMoInflAffixTemplate object or HVO.
            slot: The IMoInflAffixSlot object, its HVO, or the AffixSlot
                wrapper returned by ``project.POS.CreateAffixSlot``.
            side (str): ``prefix``, ``suffix``, ``proclitic``, or
                ``enclitic``. Case-insensitive.
            index (int, optional): Position to insert at. ``None`` (the
                default) appends. An index outside ``0..Count`` is rejected.

        Returns:
            IMoInflAffixTemplate: The template the slot was added to.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If template, slot, or side is None.
            FP_ParameterError: If side is not one of the four sides, if the
                slot is not in the template category's AllAffixSlots, or
                if index is not an integer in range.

        Example:
            >>> slot = project.POS.CreateAffixSlot(verb, "PossConcord")
            >>> template = project.MorphRules.CreateAffixTemplate(verb, "Verb Inflection")
            >>> project.MorphRules.AddSlotToTemplate(template, slot, "prefix")

        See Also:
            CreateAffixTemplate
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(template, "template")
        self._ValidateParam(slot, "slot")
        self._ValidateParam(side, "side")

        if not isinstance(side, str):
            raise FP_ParameterError(
                "side must be one of prefix, suffix, proclitic, enclitic"
            )
        prop_name = _AFFIX_TEMPLATE_SLOT_SIDES.get(side.lower())
        if prop_name is None:
            raise FP_ParameterError(
                "side must be one of prefix, suffix, proclitic, enclitic"
            )

        template = self._Resolve(template, "MoInflAffixTemplate")
        slot = self._Resolve(slot, "MoInflAffixSlot")

        # Owner can be a bare ICmObject. _Resolve casts a
        # PartOfSpeech to IPartOfSpeech so AllAffixSlots is visible.
        pos = self._Resolve(getattr(template, "Owner", None), "PartOfSpeech", allow_none=True)
        visible = None
        if getattr(pos, "ClassName", None) == "PartOfSpeech":
            visible = self.__AllAffixSlotHvos(pos)
        slot_hvo = getattr(slot, "Hvo", None)
        if (
            visible is None
            or slot_hvo is None
            or int(slot_hvo) not in visible
        ):
            raise FP_ParameterError(
                "Affix slot must be in the template category's AllAffixSlots "
                "(the category itself or an ancestor)"
            )

        sequence = getattr(template, prop_name)

        if index is None:
            insert_at = None
        elif isinstance(index, bool) or not isinstance(index, int):
            raise FP_ParameterError("index must be an integer or None")
        else:
            count = sequence.Count
            if index < 0 or index > count:
                raise FP_ParameterError(
                    f"index {index} is out of range for a slot sequence of length {count}"
                )
            insert_at = index

        with self._TransactionCM(f"Add affix slot to {prop_name}"):
            if insert_at is None:
                sequence.Add(slot)
            else:
                sequence.Insert(insert_at, slot)
            return template

    @OperationsMethod
    def MoveAffixTemplate(self, pos_or_hvo, template_or_hvo, new_index):
        """
        Move one affix template to a new position within its POS.

        Reorders ``IPartOfSpeech.AffixTemplatesOS`` via the LCM
        ``MoveTo`` sequence operation -- the collection is never cleared
        (on an owning sequence, ``Clear()`` deletes every child object,
        issue #470).

        Args:
            pos_or_hvo: The IPartOfSpeech object or HVO that owns the
                template.
            template_or_hvo: The IMoInflAffixTemplate object, its HVO, or
                the AffixTemplate wrapper returned by
                ``GetAllAffixTemplatesForPOS``.
            new_index (int): Target position, ``0``-based, in
                ``0..Count-1``.

        Returns:
            IMoInflAffixTemplate: The moved template (unchanged, when it
            is already at ``new_index``).

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If pos_or_hvo, template_or_hvo, or
                new_index is None.
            FP_ParameterError: If new_index is not an integer in range, or
                if the template is not in the POS's ``AffixTemplatesOS``.

        Example:
            >>> templates = project.MorphRules.GetAllAffixTemplatesForPOS(verb)
            >>> project.MorphRules.MoveAffixTemplate(verb, templates[1], 0)

        See Also:
            ReorderAffixTemplates, CreateAffixTemplate, GetAllAffixTemplatesForPOS
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(pos_or_hvo, "pos_or_hvo")
        self._ValidateParam(template_or_hvo, "template_or_hvo")
        self._ValidateParam(new_index, "new_index")

        if isinstance(new_index, bool) or not isinstance(new_index, int):
            raise FP_ParameterError("new_index must be an integer")

        pos = self._Resolve(pos_or_hvo, "PartOfSpeech")
        template = self._Resolve(template_or_hvo, "MoInflAffixTemplate")

        templates = getattr(pos, "AffixTemplatesOS", None)
        if templates is None:
            raise FP_ParameterError("pos has no AffixTemplatesOS")

        count = templates.Count
        if new_index < 0 or new_index >= count:
            raise FP_ParameterError(
                f"new_index {new_index} is out of range for "
                f"AffixTemplatesOS of length {count}"
            )

        cur_index = -1
        if getattr(template, "Hvo", None) is not None:
            cur_index = Members(templates, kind="OS").index_of(template)
        if cur_index < 0:
            raise FP_ParameterError(
                "template is not in the POS's AffixTemplatesOS"
            )
        if cur_index == new_index:
            return template

        with self._TransactionCM(f"Move affix template to index {new_index}"):
            templates.MoveTo(cur_index, cur_index, templates, new_index)
        return template

    @OperationsMethod
    def ReorderAffixTemplates(self, pos_or_hvo, ordered_templates):
        """
        Reorder a POS's ``AffixTemplatesOS`` to match a desired order.

        Takes the full desired order and reorders the collection in place
        via ``MoveTo`` -- never via ``Clear()``, which on an owning
        sequence deletes every child object (issue #470). All moves run
        inside a single transaction.

        Args:
            pos_or_hvo: The IPartOfSpeech object or HVO that owns the
                templates.
            ordered_templates: Every template currently in the POS's
                ``AffixTemplatesOS``, exactly once, in the target order.
                Each item may be an IMoInflAffixTemplate, its HVO, or an
                AffixTemplate wrapper.

        Returns:
            IPartOfSpeech: The POS whose templates were reordered.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If pos_or_hvo or ordered_templates is None.
            FP_ParameterError: If ordered_templates does not contain exactly
                the same templates as the POS's ``AffixTemplatesOS``.

        Example:
            >>> templates = list(project.MorphRules.GetAllAffixTemplatesForPOS(verb))
            >>> project.MorphRules.ReorderAffixTemplates(verb, list(reversed(templates)))

        See Also:
            MoveAffixTemplate, CreateAffixTemplate, GetAllAffixTemplatesForPOS
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(pos_or_hvo, "pos_or_hvo")
        self._ValidateParam(ordered_templates, "ordered_templates")

        pos = self._Resolve(pos_or_hvo, "PartOfSpeech")

        templates = getattr(pos, "AffixTemplatesOS", None)
        if templates is None:
            raise FP_ParameterError("pos has no AffixTemplatesOS")

        ordered_templates = list(ordered_templates)

        # Resolve all to objects (validates each item exists).
        ordered_hvos = []
        seen_hvo = set()
        for item in ordered_templates:
            template = self._Resolve(item, "MoInflAffixTemplate")
            hvo = template.Hvo
            if hvo in seen_hvo:
                raise FP_ParameterError("Duplicate affix template in ordered_templates")
            seen_hvo.add(hvo)
            ordered_hvos.append(hvo)

        # Partition by HVO (issue #704). AffixTemplatesOS can yield bare interface
        # views while callers pass cast handles from Object(hvo); Python set
        # membership on proxies then rejects valid reorder lists.
        current_hvos = {t.Hvo for t in templates}
        if set(ordered_hvos) != current_hvos:
            raise FP_ParameterError(
                "ordered_templates must contain exactly the same templates as the POS"
            )

        template_by_hvo = {t.Hvo: t for t in templates}
        desired_order = [template_by_hvo[hvo] for hvo in ordered_hvos]

        with self._TransactionCM("Reorder affix templates"):
            self._ApplySequenceOrder(templates, desired_order)
        return pos

    # Accepted ``kind`` spellings -> (LCM class name, factory interface name).
    # Real LCM class names are MoAdhocProhibGr / MoMorphAdhocProhib /
    # MoAlloAdhocProhib (issues #923, #935).
    _ADHOC_KINDS = {
        "grammatical": "MoAdhocProhibGr",
        "morpheme": "MoMorphAdhocProhib",
        "allomorph": "MoAlloAdhocProhib",
        "moadhocprohibgr": "MoAdhocProhibGr",
        "momorphadhocprohib": "MoMorphAdhocProhib",
        "moalloadhocprohib": "MoAlloAdhocProhib",
    }

    @OperationsMethod
    def CreateAdhocProhibition(self, kind, items=None, adjacency=None,
                               disabled=None, name=None, description=None):
        """
        Create an ad hoc co-occurrence prohibition in
        MoMorphData.AdhocCoProhibitionsOC.

        Args:
            kind (str): Which concrete type to create. Case-insensitive; either
                a friendly name or the real LCM class name:
                ``"Grammatical"`` / ``"MoAdhocProhibGr"``,
                ``"Morpheme"`` / ``"MoMorphAdhocProhib"``,
                ``"Allomorph"`` / ``"MoAlloAdhocProhib"``.
            items (list, optional): The ordered members of the prohibition.
                For ``"Morpheme"``: morpheme *analyses* (IMoMorphSynAnalysis,
                i.e. an entry's MSAs -- not the entry or the allomorph);
                for ``"Allomorph"``: allomorph forms (IMoForm). Each may be an
                LCM object, wrapper, HVO or GUID. The first item is stored as
                FirstMorphemeRA / FirstAllomorphRA and the rest as
                RestOfMorphsRS / RestOfAllosRS. Not accepted for
                ``"Grammatical"``.
            adjacency (int, optional): The Adjacency value (an int in the LCM).
                Left at the LCM default when None.
            disabled (bool, optional): Set Disabled. Left at default when None.
            name (str, optional): ``"Grammatical"`` only (the only kind that
                has Name); written to the default analysis writing system.
            description (str, optional): ``"Grammatical"`` only; as ``name``.

        Returns:
            The newly created prohibition (IMoAdhocProhibGr, IMoMorphAdhocProhib
            or IMoAlloAdhocProhib). Remove it again with ``Delete``.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If kind is None.
            FP_ParameterError: If kind is unknown, items/name/description are
                given for a kind that does not have them, an item is not the
                right class, or the project has no morphological data.

        Example:
            >>> msa = entry.MorphoSyntaxAnalysesOC[0]
            >>> prohib = project.MorphRules.CreateAdhocProhibition(
            ...     "Morpheme", items=[msa, other_msa], adjacency=1)
            >>> project.MorphRules.Delete(prohib)

        Notes:
            - Per-kind members were confirmed by live reflection: Gr has
              Name (IMultiUnicode), Description (IMultiString) and MembersOC;
              Morph has FirstMorphemeRA (IMoMorphSynAnalysis) and
              RestOfMorphsRS; Allo has FirstAllomorphRA (IMoForm) and
              RestOfAllosRS. MorphemesRS / AllomorphsRS are read-only and read
              back empty after this call (live, issue #935); read the
              First*/RestOf* fields instead.
            - Items are validated before anything is written.
            - Empty items is allowed for Morpheme/Allomorph but logs a
              warning (the rule is incomplete).

        See Also:
            GetAllAdhocCoProhibitions, Delete
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(kind, "kind")

        class_name = self._ADHOC_KINDS.get(str(kind).strip().lower())
        if class_name is None:
            raise FP_ParameterError(
                f"Unknown ad hoc prohibition kind {kind!r}; expected one of "
                "'Grammatical', 'Morpheme', 'Allomorph' or the LCM class "
                "names MoAdhocProhibGr, MoMorphAdhocProhib, MoAlloAdhocProhib"
            )

        is_gr = class_name == "MoAdhocProhibGr"
        if not is_gr and (name is not None or description is not None):
            raise FP_ParameterError(
                f"{class_name} has no Name/Description; only Grammatical "
                "prohibitions do"
            )
        if is_gr and items:
            raise FP_ParameterError(
                "items are not supported for Grammatical (MoAdhocProhibGr) "
                "prohibitions"
            )
        if adjacency is not None and (isinstance(adjacency, bool)
                                      or not isinstance(adjacency, int)):
            raise FP_ParameterError("adjacency must be an int")

        morph_data = self.project.lp.MorphologicalDataOA
        if morph_data is None:
            raise FP_ParameterError("Project has no morphological data defined")

        if not is_gr and not items:
            logger.warning(
                "CreateAdhocProhibition: %s created with no items; the rule is "
                "incomplete until members are set", class_name)

        # Resolve every item before the transaction opens.
        item_class = "MoMorphSynAnalysis" if class_name == "MoMorphAdhocProhib" else "MoForm"
        resolved = []
        if not is_gr:
            for i, item in enumerate(items or []):
                self._ValidateParam(item, f"items[{i}]")
                resolved.append(self._Resolve(item, item_class))

        factory_interface = {
            "MoAdhocProhibGr": IMoAdhocProhibGrFactory,
            "MoMorphAdhocProhib": IMoMorphAdhocProhibFactory,
            "MoAlloAdhocProhib": IMoAlloAdhocProhibFactory,
        }[class_name]
        factory = self.project.project.ServiceLocator.GetService(factory_interface)

        with self._TransactionCM(f"Create ad hoc prohibition ({class_name})"):
            new_prohib = factory.Create()
            morph_data.AdhocCoProhibitionsOC.Add(new_prohib)

            if adjacency is not None:
                new_prohib.Adjacency = adjacency
            if disabled is not None:
                new_prohib.Disabled = bool(disabled)

            if is_gr:
                wsHandle = self.project.project.DefaultAnalWs
                if name:
                    new_prohib.Name.set_String(wsHandle, TsStringUtils.MakeString(name, wsHandle))
                if description:
                    new_prohib.Description.set_String(
                        wsHandle, TsStringUtils.MakeString(description, wsHandle))
            elif resolved:
                if class_name == "MoMorphAdhocProhib":
                    new_prohib.FirstMorphemeRA = resolved[0]
                    for extra in resolved[1:]:
                        new_prohib.RestOfMorphsRS.Add(extra)
                else:
                    new_prohib.FirstAllomorphRA = resolved[0]
                    for extra in resolved[1:]:
                        new_prohib.RestOfAllosRS.Add(extra)

            return new_prohib

    # ========== DELETION ==========

    @OperationsMethod
    def Delete(self, rule_or_hvo):
        """
        Delete a morphological rule.

        Automatically determines the owning collection based on ClassName
        and removes the rule from its parent.

        Args:
            rule_or_hvo: The rule object or HVO to delete.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> ruleOps.Delete(rule)

        Warning:
            - Deletion is permanent and cannot be undone
            - Deleting a rule that is referenced elsewhere may cause errors
            - Consider disabling instead of deleting (SetDisabled)

        See Also:
            CreateCompoundRule, CreateAffixTemplate, SetDisabled
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)
        class_name = rule.ClassName

        morph_data = self.project.lp.MorphologicalDataOA

        # Locate the member first and open the undo bracket only when it was
        # found: a missing container / unmatched class / absent member must not
        # open an empty named undo entry. Membership is by HVO (issue #802):
        # collections can yield bare interface views while callers pass cast
        # handles.
        members = None
        label = None
        if class_name in ("MoEndoCompound", "MoExoCompound"):
            if morph_data is not None:
                members = self._Members(morph_data, "CompoundRulesOS")
                label = "Delete compound rule"
        elif class_name == "MoInflAffixTemplate":
            # AffixTemplatesOS lives on IPartOfSpeech, not on the base
            # ICmObject returned from .Owner / _GetObject(Hvo). (issue #467)
            owner = self._GetTypedOwner(rule)
            if owner is not None and hasattr(owner, "AffixTemplatesOS"):
                members = self._Members(owner, "AffixTemplatesOS")
                label = "Delete affix template"
        elif class_name in ("MoAdhocProhibGr", "MoMorphAdhocProhib", "MoAlloAdhocProhib"):
            if morph_data is not None:
                members = self._Members(morph_data, "AdhocCoProhibitionsOC")
                label = "Delete ad hoc prohibition"

        if members is None:
            logger.warning("MorphRule.Delete: no owning collection for %s (hvo %s)", class_name, rule.Hvo)
            return

        member = members.get(rule)
        if member is None:
            logger.warning("MorphRule.Delete: %s hvo %s not found in its collection", class_name, rule.Hvo)
            return

        with self._TransactionCM(label):
            members.remove(member)

    # ========== PROPERTIES ==========

    @OperationsMethod
    def GetName(self, rule_or_hvo, wsHandle=None):
        """
        Get the name of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.
            wsHandle: Optional writing system handle. Defaults to analysis WS.

        Returns:
            str: The rule name, or empty string if not set.

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> for rule in ruleOps.GetAll():
            ...     print(ruleOps.GetName(rule))

        See Also:
            SetName, GetDescription
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)
        wsHandle = self.__WSHandle(wsHandle)

        name = ITsString(rule.Name.get_String(wsHandle)).Text
        return name or ""

    @OperationsMethod
    def SetName(self, rule_or_hvo, name, wsHandle=None):
        """
        Set the name of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.
            name (str): The new name.
            wsHandle: Optional writing system handle. Defaults to analysis WS.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If rule_or_hvo or name is None.
            FP_ParameterError: If name is empty.

        Example:
            >>> ruleOps.SetName(rule, "Noun-Noun Compound")

        See Also:
            GetName, SetDescription
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(name, "name")

        if not name or not name.strip():
            raise FP_ParameterError("Name cannot be empty")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)
        wsHandle = self.__WSHandle(wsHandle)

        mkstr = TsStringUtils.MakeString(name, wsHandle)

        with self._TransactionCM(f"Set rule name '{name}'"):
            rule.Name.set_String(wsHandle, mkstr)

    @OperationsMethod
    def GetDescription(self, rule_or_hvo, wsHandle=None):
        """
        Get the description of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.
            wsHandle: Optional writing system handle. Defaults to analysis WS.

        Returns:
            str: The rule description, or empty string if not set.

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> for rule in ruleOps.GetAll():
            ...     print(ruleOps.GetDescription(rule))

        See Also:
            SetDescription, GetName
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)
        wsHandle = self.__WSHandle(wsHandle)

        desc = ITsString(rule.Description.get_String(wsHandle)).Text
        return desc or ""

    @OperationsMethod
    def SetDescription(self, rule_or_hvo, description, wsHandle=None):
        """
        Set the description of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.
            description (str): The new description.
            wsHandle: Optional writing system handle. Defaults to analysis WS.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If rule_or_hvo or description is None.

        Example:
            >>> ruleOps.SetDescription(rule, "Forms compound nouns")

        See Also:
            GetDescription, SetName
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(description, "description")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)
        wsHandle = self.__WSHandle(wsHandle)

        mkstr = TsStringUtils.MakeString(description, wsHandle)

        with self._TransactionCM("Set rule description"):
            rule.Description.set_String(wsHandle, mkstr)

    @OperationsMethod
    def GetStratum(self, rule_or_hvo):
        """
        Get the stratum of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.

        Returns:
            IMoStratum or None: The stratum object if set, None otherwise.

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> stratum = ruleOps.GetStratum(rule)
            >>> if stratum:
            ...     print(stratum.Name.BestAnalysisAlternative.Text)

        Notes:
            - Both compound rules and affix templates can reference a stratum
            - Strata define ordering levels for rule application
            - Returns None if no stratum is assigned

        See Also:
            SetStratum
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)

        if hasattr(rule, "StratumRA") and rule.StratumRA:
            return rule.StratumRA

        return None

    @OperationsMethod
    def SetStratum(self, rule_or_hvo, stratum):
        """
        Set the stratum of a morphological rule or template.

        Args:
            rule_or_hvo: The rule object or HVO.
            stratum: The IMoStratum object, HVO, or None to clear.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> strata = list(project.Strata.GetAll())
            >>> if strata:
            ...     ruleOps.SetStratum(rule, strata[0])

            >>> # Clear stratum assignment
            >>> ruleOps.SetStratum(rule, None)

        See Also:
            GetStratum
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)

        if hasattr(rule, "StratumRA"):
            # Resolution hoisted out of both branches so an unresolvable HVO
            # raises before the transaction opens (reference-setter decision,
            # batch 8), collapsing the two assignments into one bracket.
            if stratum is not None and isinstance(stratum, int):
                stratum = self.project.Object(stratum)

            with self._TransactionCM("Set rule stratum"):
                rule.StratumRA = stratum

    @OperationsMethod
    def IsDisabled(self, rule_or_hvo):
        """
        Check if a morphological rule is disabled.

        Args:
            rule_or_hvo: The rule object or HVO.

        Returns:
            bool: True if the rule is disabled, False otherwise.

        Raises:
            FP_NullParameterError: If rule_or_hvo is None.

        Example:
            >>> for rule in ruleOps.GetAllCompoundRules():
            ...     status = "disabled" if ruleOps.IsDisabled(rule) else "active"
            ...     print(f"{ruleOps.GetName(rule)}: {status}")

        Notes:
            - Returns False if the rule type does not have a Disabled property

        See Also:
            SetDisabled
        """
        self._ValidateParam(rule_or_hvo, "rule_or_hvo")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)

        if hasattr(rule, "Disabled"):
            return rule.Disabled

        return False

    @OperationsMethod
    def SetDisabled(self, rule_or_hvo, disabled):
        """
        Set the disabled state of a morphological rule.

        Args:
            rule_or_hvo: The rule object or HVO.
            disabled (bool): True to disable the rule, False to enable.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If rule_or_hvo or disabled is None.

        Example:
            >>> ruleOps.SetDisabled(rule, True)   # Disable
            >>> ruleOps.SetDisabled(rule, False)  # Enable

        Notes:
            - No-op if the rule type does not have a Disabled property

        See Also:
            IsDisabled
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(rule_or_hvo, "rule_or_hvo")
        self._ValidateParam(disabled, "disabled")

        rule = self._Resolve(rule_or_hvo, _RULE_CLASSES)

        # hasattr guard stays OUTSIDE the bracket: a rule type without the
        # property is a genuine no-op and must not open an empty unit of work.
        if hasattr(rule, "Disabled"):
            with self._TransactionCM("Set morphological rule disabled flag"):
                rule.Disabled = bool(disabled)

    # ========== DUPLICATION ==========

    @OperationsMethod
    def Duplicate(self, item_or_hvo, insert_after=True, deep=True):
        """
        Duplicate a morphological rule or template, creating a copy with a new GUID.

        Handles compound rules (MoEndoCompound, MoExoCompound) and affix
        templates (MoInflAffixTemplate). Uses the appropriate factory for
        each type and inserts into the correct owning collection.

        Args:
            item_or_hvo: The rule object or HVO to duplicate.
            insert_after (bool): If True (default), insert after the source.
                If False, insert at end of collection.
            deep (bool): If True (default), copy reference sequences (slot
                assignments for affix templates). If False, only copy simple
                properties.

                Note: this default (True) matches LexEntry/Text (deep by
                default); it differs from Media/Wordform (deep=False by
                default). See issue #203 -- the split is deliberate per
                object family, not an inconsistency to "fix" elsewhere.

        Returns:
            The newly created duplicate with a new GUID.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If item_or_hvo is None.
            FP_ParameterError: If the rule type is not supported for duplication.

        Example:
            >>> copy = ruleOps.Duplicate(compound_rule)
            >>> print(ruleOps.GetName(copy))

            >>> # Deep copy affix template (includes slot references)
            >>> copy = ruleOps.Duplicate(template, deep=True)

        Notes:
            - Factory.Create() automatically generates a new GUID
            - Simple properties copied: Name, Description (MultiString)
            - Reference property copied: StratumRA
            - Boolean properties copied: Disabled, HeadLast, Final (where applicable)
            - A compound rule is copied complete: its left, right and result
              MSAs (part of speech, inflection class, production
              restrictions) and its linker (a new linker object) are copied,
              so the duplicate loads in HermitCrab
            - deep=True for affix templates copies PrefixSlotsRS, SuffixSlotsRS,
              ProcliticSlotsRS, EncliticSlotsRS (references to existing slot objects)

        See Also:
            CreateCompoundRule, CreateAffixTemplate, Delete
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(item_or_hvo, "item_or_hvo")

        source = self._Resolve(item_or_hvo, _RULE_CLASSES)
        class_name = source.ClassName

        with self._TransactionCM(f"Duplicate {class_name}"):
            # Create duplicate and add to owning collection
            if class_name in ("MoEndoCompound", "MoExoCompound"):
                duplicate = self.__DuplicateCompoundRule(source, class_name, insert_after)
            elif class_name == "MoInflAffixTemplate":
                duplicate = self.__DuplicateAffixTemplate(source, insert_after)
            else:
                raise FP_ParameterError(f"Unsupported rule type for duplication: {class_name}")

            # Copy MultiString properties (AFTER adding to parent)
            duplicate.Name.CopyAlternatives(source.Name)
            duplicate.Description.CopyAlternatives(source.Description)

            # Copy Reference Atomic (RA) properties
            if hasattr(source, "StratumRA") and source.StratumRA:
                duplicate.StratumRA = source.StratumRA

            # Copy boolean properties (where applicable)
            if hasattr(source, "Disabled"):
                duplicate.Disabled = source.Disabled
            if hasattr(source, "HeadLast"):
                duplicate.HeadLast = source.HeadLast
            if hasattr(source, "Final"):
                duplicate.Final = source.Final

            # Deep copy: reference sequences for affix templates
            if deep and class_name == "MoInflAffixTemplate":
                for slot_prop in ("PrefixSlotsRS", "SuffixSlotsRS", "ProcliticSlotsRS", "EncliticSlotsRS"):
                    if hasattr(source, slot_prop) and hasattr(duplicate, slot_prop):
                        src_slots = getattr(source, slot_prop)
                        dst_slots = getattr(duplicate, slot_prop)
                        for slot in src_slots:
                            dst_slots.Add(slot)

            return duplicate

    def __DuplicateCompoundRule(self, source, class_name, insert_after):
        """Create and insert a duplicate compound rule."""
        if class_name == "MoEndoCompound":
            factory = self.project.project.ServiceLocator.GetService(IMoEndoCompoundFactory)
        else:
            factory = self.project.project.ServiceLocator.GetService(IMoExoCompoundFactory)

        # Reached only from inside Duplicate's bracket, so this transaction
        # joins that one (nesting-aware per B1). Stated anyway so the site is
        # grep-auditable per D5.
        with self._TransactionCM("Duplicate compound rule"):
            duplicate = factory.Create()
            morph_data = self.project.lp.MorphologicalDataOA

            if insert_after:
                # Index by HVO (issue #537). CompoundRulesOS can yield bare interface
                # views whose Python identity differs from source.
                self._Members(morph_data, "CompoundRulesOS").insert_after(source, duplicate)
            else:
                morph_data.CompoundRulesOS.Add(duplicate)

            # A rule without its three MSAs cannot be loaded by HermitCrab,
            # so the copy gets them, filled from the source's.
            for side in _COMPOUND_MSA_SIDES:
                new_msa = self.__NewCompoundMsa(duplicate, side)
                old_msa = self.__MsaFor(source, side)
                if old_msa is None:
                    continue
                if old_msa.PartOfSpeechRA is not None:
                    new_msa.PartOfSpeechRA = old_msa.PartOfSpeechRA
                if old_msa.InflectionClassRA is not None:
                    new_msa.InflectionClassRA = old_msa.InflectionClassRA
                for restriction in old_msa.ProdRestrictRC:
                    new_msa.ProdRestrictRC.Add(restriction)
            if source.LinkerOA is not None:
                new_linker = self.__NewLinker(
                    duplicate, source.LinkerOA.MorphTypeRA)
                new_linker.Form.CopyAlternatives(source.LinkerOA.Form)

            return duplicate

    def __DuplicateAffixTemplate(self, source, insert_after):
        """Create and insert a duplicate affix template on the same POS."""
        factory = self.project.project.ServiceLocator.GetService(IMoInflAffixTemplateFactory)

        # Reached only from inside Duplicate's bracket, so this transaction
        # joins that one (nesting-aware per B1). Stated anyway so the site is
        # grep-auditable per D5.
        with self._TransactionCM("Duplicate affix template"):
            duplicate = factory.Create()

            owner = self._GetTypedOwner(source)
            if owner is None:
                raise FP_ParameterError("Affix template has no owning Part of Speech")

            if insert_after:
                # Index by HVO (issue #537). AffixTemplatesOS can yield bare interface
                # views whose Python identity differs from source.
                self._Members(owner, "AffixTemplatesOS").insert_after(source, duplicate)
            else:
                owner.AffixTemplatesOS.Add(duplicate)

            return duplicate

    # ========== SYNC INTEGRATION METHODS ==========

    @OperationsMethod
    def GetSyncableProperties(self, item):
        """
        Get dictionary of syncable properties for cross-project synchronization.

        Args:
            item: The rule or template object.

        Returns:
            dict: Dictionary mapping property names to their values.

        Example:
            >>> props = ruleOps.GetSyncableProperties(rule)
            >>> print(props.keys())
            dict_keys(['Name', 'Description', 'StratumGuid', 'Disabled'])

        Notes:
            - Returns all MultiString properties (all writing systems)
            - Returns boolean properties (Disabled, HeadLast, Final)
            - Returns StratumGuid as string (GUID of referenced stratum)
            - Returns Adjacency as int on ad hoc co-prohibitions only
              (MoAdhocProhib*; issue #874 / #826 slice)
        """
        rule = self._Resolve(item, _RULE_CLASSES)

        # Get all writing systems for MultiString properties
        # Fix: ILgWritingSystemFactory does not expose a .WritingSystems
        # property; enumerate via the wrapper's WritingSystemOperations.GetAll(),
        # which returns CoreWritingSystemDefinition objects with .Id / .Handle.
        all_ws = {ws.Id: ws.Handle for ws in self.project.WritingSystems.GetAll()}

        props = {}

        # MultiString properties
        for prop_name in ["Name", "Description"]:
            if hasattr(rule, prop_name):
                prop_obj = getattr(rule, prop_name)
                ws_values = {}
                for ws_id, ws_handle in all_ws.items():
                    text = ITsString(prop_obj.get_String(ws_handle)).Text
                    if text:
                        ws_values[ws_id] = text
                if ws_values:
                    props[prop_name] = ws_values

        # Boolean properties
        for prop_name in ["Disabled", "HeadLast", "Final"]:
            if hasattr(rule, prop_name):
                props[prop_name] = getattr(rule, prop_name)

        # Reference Atomic (RA) properties - return GUID as string
        if hasattr(rule, "StratumRA") and rule.StratumRA:
            props["StratumGuid"] = str(rule.StratumRA.Guid)

        # Ad hoc co-prohibition scalar (IMoAdhocProhib*.Adjacency is int).
        # issue #874: emit so sync copy round-trips via base int apply path.
        if hasattr(rule, "Adjacency"):
            props["Adjacency"] = int(rule.Adjacency)

        return props

    @OperationsMethod
    def ApplySyncableProperties(self, item, props, ws_map=None, fill_gaps=False):
        """Apply syncable properties (from GetSyncableProperties) onto an item.

        Inherited from BaseOperations; declared on the concrete class so static
        API indexers see it. The base implementation handles every property
        shape this class's GetSyncableProperties emits.
        """
        return super().ApplySyncableProperties(item, props, ws_map, fill_gaps=fill_gaps)

    @OperationsMethod
    def CompareTo(self, item1, item2, ops1=None, ops2=None):
        """
        Compare two morphological rules and return detailed differences.

        Args:
            item1: First rule to compare (from source project).
            item2: Second rule to compare (from target project).
            ops1: Optional MorphRuleOperations instance for item1's project.
                 Defaults to self.
            ops2: Optional MorphRuleOperations instance for item2's project.
                 Defaults to self.

        Returns:
            tuple: (is_different, differences) where:
                - is_different (bool): True if items differ
                - differences (dict): Maps property names to (value1, value2) tuples

        Example:
            >>> is_diff, diffs = ruleOps.CompareTo(rule1, rule2)
            >>> if is_diff:
            ...     for prop, (val1, val2) in diffs.items():
            ...         print(f"{prop}: {val1} -> {val2}")
        """
        if ops1 is None:
            ops1 = self
        if ops2 is None:
            ops2 = self

        props1 = ops1.GetSyncableProperties(item1)
        props2 = ops2.GetSyncableProperties(item2)

        is_different = False
        differences = {}

        all_keys = set(props1.keys()) | set(props2.keys())
        for key in all_keys:
            val1 = props1.get(key)
            val2 = props2.get(key)

            if val1 != val2:
                is_different = True
                differences[key] = (val1, val2)

        return (is_different, differences)

    # ========== PRIVATE HELPERS ==========

    def __AllAffixSlotHvos(self, pos):
        """HVOs in ``IPartOfSpeech.AllAffixSlots``, or None if that property is absent.

        Confirmed on the live interface with ``clr.GetClrType``:
        ``AllAffixSlots`` is ``IEnumerable<IMoInflAffixSlot>``. It is the
        category's own affix slots plus the owner's ``AllAffixSlots``,
        walking up. There is no same-owner HVO fallback.
        """
        import clr
        from SIL.LCModel import IPartOfSpeech as PartOfSpeechIface

        prop = clr.GetClrType(PartOfSpeechIface).GetProperty("AllAffixSlots")
        if prop is None:
            return None
        try:
            slots = pos.AllAffixSlots
        except AttributeError:
            return None
        if slots is None:
            return set()
        return {int(item.Hvo) for item in slots}

    # ---- compound rule helpers ----

    def __CheckSide(self, rule, which):
        if which not in _COMPOUND_MSA_SIDES:
            raise FP_ParameterError(
                f"which must be one of {list(_COMPOUND_MSA_SIDES)}; got {which!r}"
            )

    def __MsaFor(self, rule, which):
        """The IMoStemMsa on ``which`` (None if absent)."""
        self.__CheckSide(rule, which)
        if which == "left":
            return rule.LeftMsaOA
        if which == "right":
            return rule.RightMsaOA
        if rule.ClassName == "MoEndoCompound":
            return rule.OverridingMsaOA
        return rule.ToMsaOA

    def __NewCompoundMsa(self, rule, which):
        """Create a MoStemMsa and attach it to ``rule`` on ``which``."""
        with self._TransactionCM("Create compound rule MSA"):
            msa = self.project.project.ServiceLocator.GetService(IMoStemMsaFactory).Create()
            if which == "left":
                rule.LeftMsaOA = msa
            elif which == "right":
                rule.RightMsaOA = msa
            elif rule.ClassName == "MoEndoCompound":
                rule.OverridingMsaOA = msa
            else:
                rule.ToMsaOA = msa
            return msa

    def __PosFor(self, pos):
        if pos is None or pos is CLEAR:
            return None
        return self._Resolve(pos, "PartOfSpeech")

    def __InflClassFor(self, icl):
        if icl is None or icl is CLEAR:
            return None
        return self._Resolve(icl, "MoInflClass")

    def __ProdRestrictionsFor(self, features):
        """Resolve a list of exception features; None stays None.

        A string is looked up by name among ProdRestrictOA; any other item
        must be a member of that list (inflection classes are refused).
        """
        if features is None:
            return None
        if features is CLEAR:
            return []
        morph_data = self.project.lp.MorphologicalDataOA
        plist = None if morph_data is None else morph_data.ProdRestrictOA
        members = {} if plist is None else {
            f.Hvo: f for f in plist.ReallyReallyAllPossibilities
        }
        out = []
        for item in features:
            if isinstance(item, str):
                found = self.project.InflectionFeatures.ExceptionFeatureFind(item)
                if found is None:
                    raise FP_ParameterError(
                        f"No exception feature named {item!r}; create it with "
                        "InflectionFeatures.ExceptionFeatureCreate."
                    )
                out.append(found)
                continue
            obj = self._Resolve(item, "CmPossibility")
            if obj.Hvo not in members:
                raise FP_ParameterError(
                    f"{getattr(obj, 'ClassName', obj)!r} is not an exception "
                    "feature of this project (ProdRestrictOA); inflection "
                    "classes are not production restrictions."
                )
            out.append(members[obj.Hvo])
        return out

    def __ReplaceRC(self, rc, items):
        with self._TransactionCM("Replace reference collection"):
            rc.Clear()
            for it in items:
                rc.Add(it)

    def __HeadSide(self, rule, role):
        """Which MSA ("left"/"right") holds the head or non-head set."""
        head_is_right = True
        if rule.ClassName == "MoEndoCompound":
            head_is_right = bool(rule.HeadLast)
        if role == "head":
            return "right" if head_is_right else "left"
        return "left" if head_is_right else "right"

    def __SetProdRestrictions(self, rule, role, items):
        side = self.__HeadSide(rule, role)
        msa = self.__MsaFor(rule, side)
        if msa is None:
            msa = self.__NewCompoundMsa(rule, side)
        self.__ReplaceRC(msa.ProdRestrictRC, items)

    def __GetProdRestrictions(self, rule, role):
        msa = self.__MsaFor(rule, self.__HeadSide(rule, role))
        return [] if msa is None else list(msa.ProdRestrictRC)

    def __VernWS(self, wsHandle):
        if wsHandle is None:
            return self.project.project.DefaultVernWs
        return self.project._FLExProject__WSHandle(
            wsHandle, self.project.project.DefaultVernWs)

    def __LinkerMorphType(self):
        """The morph type a compound linker carries ("infixing interfix").

        FieldWorks defines the interfix morph types for elements that join
        two parts (MorphTypeSwapLogic.cs, GUID 18d9b1c3-b5b6-4c07-b92c-
        2fe1d2281bd4); the model types Linker as a MoAffixForm
        (MasterFieldWorksModel7.0.xml). Resolved by name, as
        LexEntryOperations does.
        """
        mt = find_morph_type(self.project, "infixing interfix")
        if mt is None:
            raise FP_ParameterError(
                "This project has no 'infixing interfix' morph type, which a "
                "compound linker needs; restore the default morph types."
            )
        return mt

    def __NewLinker(self, rule, morph_type=None):
        """Create an owned linker (MoAffixAllomorph) on ``rule`` and return it."""
        with self._TransactionCM("Create compound rule linker"):
            if morph_type is None:
                morph_type = self.__LinkerMorphType()
            # MoForm initialisation casts its owner to ILexEntry (live probe,
            # 2026-12-11: InvalidCastException when the owner is the rule), so
            # a new form cannot be created directly under a compound rule.
            # Create it under a throwaway entry, move it to the rule, delete
            # the entry; all inside the caller's unit of work. The finally
            # removes the entry even if a step in between raises.
            sl = self.project.project.ServiceLocator
            temp_entry = sl.GetService(ILexEntryFactory).Create()
            try:
                linker = sl.GetService(IMoAffixAllomorphFactory).Create()
                temp_entry.LexemeFormOA = linker
                linker.MorphTypeRA = morph_type
                rule.LinkerOA = linker
            finally:
                temp_entry.Delete()
            return linker

    def __WriteLinker(self, rule, form, wsHandle):
        """Set the linker text, creating the owned form if needed."""
        with self._TransactionCM("Write compound rule linker"):
            ws = self.__VernWS(wsHandle)
            linker = rule.LinkerOA
            if linker is None:
                linker = self.__NewLinker(rule)
            linker.Form.set_String(ws, TsStringUtils.MakeString(form, ws))

    def __WSHandle(self, wsHandle):
        """Get writing system handle, defaulting to analysis WS."""
        if wsHandle is None:
            return self.project.project.DefaultAnalWs
        return self.project._FLExProject__WSHandle(wsHandle, self.project.project.DefaultAnalWs)

    def __WalkPOSForTemplates(self, pos):
        """Recursively yield affix templates from a POS and its subcategories."""
        for template in pos.AffixTemplatesOS:
            yield template
        for raw in pos.SubPossibilitiesOS:
            sub = concrete(raw)
            yield from self.__WalkPOSForTemplates(sub)
