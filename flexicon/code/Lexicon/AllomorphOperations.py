#
#   AllomorphOperations.py
#
#   Class: AllomorphOperations
#          Allomorph operations for FieldWorks Language Explorer
#          projects via SIL Language and Culture Model (LCM) API.
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2025
#

import logging
from collections import namedtuple

logger = logging.getLogger(__name__)

# --- Structured result for RemoveOrphaned (issue #231, slice 1) ------------

RemovedAlternateAllomorph = namedtuple(
    "RemovedAlternateAllomorph", ("entry_hvo", "allomorph_hvo", "class_name", "reason")
)
RemovedAlternateAllomorph.__doc__ = """
One alternate allomorph removed from ILexEntry.AlternateFormsOS by
AllomorphOperations.RemoveOrphaned.

Fields:
    entry_hvo (int): Hvo of the owning ILexEntry.
    allomorph_hvo (int): Hvo of the removed allomorph.
    class_name (str): ClassName of the removed allomorph.
    reason (str): Machine-readable removal reason (e.g. ``duplicate_lexeme``).
"""

EntryAlternateOrphanBreakdown = namedtuple(
    "EntryAlternateOrphanBreakdown", ("entry_hvo", "removed_count", "kept_count")
)

RemoveOrphanedAlternatesResult = namedtuple(
    "RemoveOrphanedAlternatesResult",
    ("removed_count", "kept_count", "removed", "by_entry"),
)
RemoveOrphanedAlternatesResult.__doc__ = """
Structured result for AllomorphOperations.RemoveOrphaned.
"""

# Import BaseOperations parent class
from ..BaseOperations import BaseOperations, OperationsMethod, wrap_enumerable

# Import FLEx LCM types
from SIL.LCModel import (
    IMoStemAllomorph,  # kept for liblcm contract scan
    IMoAffixAllomorph,  # kept for liblcm contract scan
    IMoAffixForm,  # kept for liblcm contract scan
    IMoStemAllomorphFactory,
    IMoAffixAllomorphFactory,
    IMoAffixProcessFactory,
    IMoCopyFromInputFactory,
    IMoInsertPhonesFactory,
    IMoInsertNCFactory,
    IMoModifyFromInputFactory,
    IPhVariableFactory,
    IPhIterationContextFactory,
    IPhSequenceContextFactory,
    IPhSimpleContextSegFactory,
    IPhSimpleContextNCFactory,
    IPhSimpleContextBdryFactory,
    LangProjectTags,
    ILexEntry,  # kept for liblcm contract scan
    ILexEntryRepository,
    IPartOfSpeech,  # kept for liblcm contract scan
    IPhEnvironment,  # kept for liblcm contract scan
    LexEntryTags,
    PartOfSpeechTags,
)
from SIL.LCModel.Core.KernelInterfaces import ITsString
from SIL.LCModel.Core.Text import TsStringUtils

# Import flexlibs exceptions
from ..FLExProject import (
    FP_ParameterError,
)

# Import string utilities
from ..Shared.string_utils import normalize_text

# Import shared morph-type resolution utilities (single source of truth
# shared with LexEntryOperations.Create -- see issue #213/#214)
from ..Shared.morph_type_utils import find_morph_type, is_stem_morph_type, morph_type_not_found_error
# Import shared feature-structure spec conversion (C4 wire format <->
# MakeFeatStruc spec), shared with MSAOperations -- see issue #581.
from ..Shared.feature_struc_utils import c4_to_feat_struc_spec, feat_struc_spec_to_c4
from ..lcm_casting import get_pos_from_msa
from ..Shared.object_resolution import concrete

from ..Shared.rule_patterns import Seg, NC, Boundary
from ..Shared.affix_process_spec import (
    AnyPart, IterationPart, CopyInput, InsertPhones, InsertNC, ModifyInput,
)

# Import wrapper classes
from .allomorph import Allomorph
from .allomorph_collection import AllomorphCollection


class AllomorphOperations(BaseOperations):
    """
    This class provides operations for managing allomorphs in a FieldWorks project.

    Allomorphs are variant forms of morphemes that appear in different phonological
    or morphological contexts. For example, the English plural morpheme has
    allomorphs "-s", "-es", and "-en" (ox/oxen).

    Usage::

        from flexicon import FLExProject, AllomorphOperations

        project = FLExProject()
        project.OpenProject("my project", writeEnabled=True)

        allomorphOps = AllomorphOperations(project)

        # Get entry
        entry = project.LexiconAllEntries()[0]

        # Get all allomorphs for an entry
        for allomorph in allomorphOps.GetAll(entry):
            form = allomorphOps.GetForm(allomorph)
            print(f"Allomorph: {form}")

        # Create a new allomorph
        morphType = project.lp.MorphTypesOA.PossibilitiesOS[0]
        allomorph = allomorphOps.Create(entry, "walk", morphType)

        # Set phonological environment
        env = project.lp.PhonologicalDataOA.EnvironmentsOS[0]
        allomorphOps.AddPhoneEnv(allomorph, env)

        project.CloseProject()
    """

    def __init__(self, project):
        """
        Initialize AllomorphOperations with a FLExProject instance.

        Args:
            project: The FLExProject instance to operate on.
        """
        super().__init__(project)

    def _GetSequence(self, parent):
        """
        Specify which sequence to reorder for allomorphs.
        For Allomorph, we reorder entry.AlternateFormsOS
        """
        return parent.AlternateFormsOS

    @wrap_enumerable
    @OperationsMethod
    def GetAll(self, entry_or_hvo=None):
        """
        Get all allomorphs for a lexical entry, or all allomorphs in the entire project.

        Returns a smart collection of wrapped allomorph objects that transparently
        handle the two concrete types (MoStemAllomorph and MoAffixAllomorph).

        Args:
            entry_or_hvo: The ILexEntry object or HVO. If None, iterates all allomorphs
                         in the entire project.

        Returns:
            AllomorphCollection[Allomorph]: Smart collection of Allomorph wrapper objects
                showing type breakdown and supporting filtered queries.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>>
            >>> # Get all allomorphs for specific entry
            >>> allomorphs = allomorphOps.GetAll(entry)
            >>> print(allomorphs)  # Shows type breakdown
            # AllomorphCollection (8 total)
            #   MoStemAllomorph: 5 (62%)
            #   MoAffixAllomorph: 3 (38%)
            >>>
            >>> # Iterate through wrapped objects
            >>> for allomorph in allomorphs:
            ...     print(f"Form: {allomorph.form}, Type: {allomorph.class_type}")
            Form: run, Type: MoStemAllomorph
            Form: ran, Type: MoStemAllomorph
            Form: running, Type: MoStemAllomorph
            >>>
            >>> # Filter by type
            >>> stems = allomorphs.stem_allomorphs()
            >>> print(f"Found {len(stems)} stem allomorphs")
            Found 5 stem allomorphs
            >>>
            >>> # Filter by form
            >>> ing_forms = allomorphs.filter(form_contains='ing')
            >>> for allomorph in ing_forms:
            ...     print(allomorph.form)
            running
            >>>
            >>> # Chain filters
            >>> ing_stems = allomorphs.stem_allomorphs().filter(form_contains='ing')
            >>>
            >>> # Get ALL allomorphs in entire project
            >>> all_project_allomorphs = allomorphOps.GetAll()
            >>> print(f"Project has {len(all_project_allomorphs)} allomorphs")

        Notes:
            - Returns AllomorphCollection (smart collection) not raw generator
            - When entry_or_hvo is provided:
              - Returns the lexeme form first (if it exists)
              - Then returns all alternate forms
              - Order follows FLEx database order
              - Returns empty collection if entry has no allomorphs
            - When entry_or_hvo is None:
              - Iterates ALL entries in the project
              - For each entry, yields lexeme form then alternate forms
              - Useful for project-wide allomorph operations
            - AllomorphCollection shows type breakdown and supports filtering
            - Use convenience methods like stem_allomorphs() and affix_allomorphs()
            - Use filter() for form-based filtering
            - Use where() for complex custom filtering
            - Individual items are Allomorph wrapper objects with properties like
              form, environment, is_stem_allomorph, is_affix_allomorph
            - Items can be passed straight back into other AllomorphOperations
              methods (e.g. ``GetForm(item)``, ``SetForm(item, ...)``,
              ``Delete(item)``) -- the resolver unwraps the wrapper internally
              (issue #449). A caller performing a direct pythonnet cast, e.g.
              ``IMoStemAllomorph(item)``, must use ``item.lcm_object`` instead
              (``IMoStemAllomorph(item.lcm_object)``), since pythonnet cannot
              cast a Python wrapper instance.

        See Also:
            Create, GetForm, AllomorphCollection, Allomorph
        """
        # Collect all allomorphs
        allomorphs = []

        if entry_or_hvo is None:
            # Iterate ALL allomorphs in entire project
            for entry in self.project.lexDB.Entries:
                # First add the lexeme form if it exists
                if entry.LexemeFormOA:
                    allomorphs.append(Allomorph(entry.LexemeFormOA))

                # Then add all alternate forms
                for allomorph in entry.AlternateFormsOS:
                    allomorphs.append(Allomorph(allomorph))
        else:
            # Iterate allomorphs for specific entry
            entry = self._Resolve(entry_or_hvo, "LexEntry")

            # First add the lexeme form if it exists
            if entry.LexemeFormOA:
                allomorphs.append(Allomorph(entry.LexemeFormOA))

            # Then add all alternate forms
            for allomorph in entry.AlternateFormsOS:
                allomorphs.append(Allomorph(allomorph))

        # Return smart collection
        return AllomorphCollection(allomorphs)

    @OperationsMethod
    def Create(self, entry_or_hvo, form, morphType=None, wsHandle=None):
        """
        Create a new allomorph for a lexical entry.

        Args:
            entry_or_hvo: The ILexEntry object or HVO.
            form (str): The allomorph form (e.g., "-ing", "walk", "pre-").
            morphType (IMoMorphType | str | None): The morpheme type.  Pass an
                IMoMorphType object, a name string (e.g. 'suffix', '=enclitic',
                '-prefix'), or None to inherit from the entry's LexemeFormOA
                morph type (matching FLEx GUI behaviour).  Display markers are
                stripped automatically so UI-copied names resolve correctly.
            wsHandle: Optional writing system handle. Defaults to vernacular WS.

        Returns:
            IMoForm: The newly created allomorph object.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If entry_or_hvo or form is None.
            FP_ParameterError: If form is empty or entry has no LexemeFormOA when
                morphType is not provided.

        Example:
            >>> # Create allomorph with inherited morph type (default)
            >>> entry = project.LexEntry.Create("run")
            >>> allomorph = project.Allomorphs.Create(entry, "running")
            >>> print(project.Allomorphs.GetForm(allomorph))
            running

            >>> # Create with explicit morph type
            >>> allomorph = project.Allomorphs.Create(entry, "ran", morphType="prefix")

            >>> # Create with specific writing system
            >>> allomorph = project.Allomorphs.Create(entry, "rʌn",
            ...                                        wsHandle=project.WSHandle('en-fonipa'))

        Notes:
            - The allomorph is added to the entry's alternate forms list
            - If the entry has no lexeme form, this becomes the lexeme form
            - Otherwise, it's added as an alternate form
            - By default, inherits morph type from entry's LexemeFormOA (matches FLEx)
            - Correct allomorph class (MoStemAllomorph vs MoAffixAllomorph) is
              automatically chosen based on morph type

        See Also:
            Delete, GetAll, SetForm
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(entry_or_hvo, "entry_or_hvo")
        self._ValidateParam(form, "form")

        self._ValidateStringNotEmpty(form, "form")

        entry = self._Resolve(entry_or_hvo, "LexEntry")
        wsHandle = self.__WSHandle(wsHandle)

        # Accept morph type as a string name (with or without display markers).
        # Uses the SAME resolver as LexEntryOperations.Create (see issue #213)
        # so '=enclitic', 'proclitic=', '-suffix', etc. all resolve identically
        # regardless of which operations class is used.
        if isinstance(morphType, str):
            resolved = find_morph_type(self.project, morphType)
            if resolved is None:
                raise FP_ParameterError(morph_type_not_found_error(morphType))
            morphType = resolved

        # If no morphType provided, inherit from entry's LexemeFormOA (FLEx behavior)
        if morphType is None:
            if not entry.LexemeFormOA or not entry.LexemeFormOA.MorphTypeRA:
                raise FP_ParameterError(
                    "Cannot inherit morph type: entry has no LexemeFormOA with MorphTypeRA. "
                    "Either provide morphType parameter or ensure entry has a lexeme form."
                )
            morphType = entry.LexemeFormOA.MorphTypeRA

        # Create the new allomorph using the appropriate factory based on morph type
        if self.__IsStemType(morphType):
            factory = self.project.project.ServiceLocator.GetService(IMoStemAllomorphFactory)
        else:
            factory = self.project.project.ServiceLocator.GetService(IMoAffixAllomorphFactory)

        with self._TransactionCM(f"Create allomorph '{form}'"):
            allomorph = factory.Create()

            # Add to entry (must be done before setting properties)
            # If no lexeme form, set as lexeme, else add as alternate
            if not entry.LexemeFormOA:
                entry.LexemeFormOA = allomorph
            else:
                entry.AlternateFormsOS.Add(allomorph)

            # Set form
            mkstr = TsStringUtils.MakeString(form, wsHandle)
            allomorph.Form.set_String(wsHandle, mkstr)

            # Set morph type
            allomorph.MorphTypeRA = morphType

            return allomorph

    @OperationsMethod
    def Delete(self, allomorph_or_hvo):
        """
        Delete an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO to delete.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo is None.
            FP_ParameterError: If the allomorph is in use or cannot be deleted.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if len(allomorphs) > 1:
            ...     allomorphOps.Delete(allomorphs[-1])

        Warning:
            - Deleting an allomorph that is in use in analyses may cause issues
            - If deleting the lexeme form and alternates exist, the first
              alternate becomes the new lexeme form
            - Deletion is permanent and cannot be undone
            - Consider checking usage in texts before deletion

        Notes:
            - Removes the allomorph from the entry's forms collection
            - All references to this allomorph in analyses are affected

        See Also:
            Create, GetAll
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        # Get the owning entry. allomorph.Owner is typed as ICmObject and
        # does not expose LexemeFormOA / AlternateFormsOS; cast to the
        # concrete interface so the typed collections are reachable.
        owner = self._GetTypedOwner(allomorph)
        if owner is None:
            raise FP_ParameterError("Allomorph has no owning entry")

        target_hvo = int(allomorph.Hvo)
        lexeme = owner.LexemeFormOA if hasattr(owner, "LexemeFormOA") else None
        is_lexeme = lexeme is not None and int(lexeme.Hvo) == target_hvo

        members = member_to_remove = None
        if not is_lexeme and hasattr(owner, "AlternateFormsOS"):
            # Membership by HVO (issue #812). AlternateFormsOS can yield bare
            # interface views while callers pass cast handles from Object(hvo);
            # Remove with the wrong proxy is a silent no-op on live LCM (cf. #646).
            members = self._Members(owner, "AlternateFormsOS")
            member_to_remove = members.get(target_hvo)
            if member_to_remove is None:
                raise FP_ParameterError(
                    "Allomorph is not a member of AlternateFormsOS"
                )

        # An affix process parks sequence/iteration members in
        # PhonologicalDataOA.ContextsOS; snapshot them before the process
        # goes, then remove them with it so none leak.
        pool_members = []
        if allomorph.ClassName == "MoAffixProcess":
            pool_members = self.__AffixProcessPoolMembers(concrete(allomorph))

        # Check if this is the lexeme form or an alternate
        with self._TransactionCM("Delete allomorph"):
            if is_lexeme:
                # Deleting the lexeme form
                # If there are alternates, promote the first one to lexeme
                if owner.AlternateFormsOS.Count > 0:
                    # Assign while it is still owned by AlternateFormsOS:
                    # LCM moves it (and deletes the old lexeme form).
                    # RemoveAt first would delete the promoted form, and the
                    # assignment then raises LcmObjectDeletedException.
                    new_lexeme = owner.AlternateFormsOS[0]
                    owner.LexemeFormOA = new_lexeme
                else:
                    # No alternates, just clear the lexeme form
                    owner.LexemeFormOA = None
            elif member_to_remove is not None:
                members.remove(member_to_remove)
            self.__RemovePoolMembers(pool_members)

    @OperationsMethod
    def Duplicate(self, item_or_hvo, insert_after=True, deep=False):
        """
        Duplicate an allomorph, creating a new copy with a new GUID.

        Args:
            item_or_hvo: The IMoForm object or HVO to duplicate.
            insert_after (bool): If True (default), insert after the source allomorph.
                                If False, insert at end of parent's alternate forms list.
            deep (bool): Accepted for API uniformity across Operations classes. Allomorph has no owned objects, so this parameter is ignored.

        Returns:
            IMoForm: The newly created duplicate allomorph with a new GUID.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If item_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if len(allomorphs) > 1:  # Don't duplicate lexeme form
            ...     # Duplicate an alternate form
            ...     dup = allomorphOps.Duplicate(allomorphs[1])
            ...     print(f"Original: {allomorphOps.GetGuid(allomorphs[1])}")
            ...     print(f"Duplicate: {allomorphOps.GetGuid(dup)}")
            ...     print(f"Form: {allomorphOps.GetForm(dup)}")
            Original: 12345678-1234-1234-1234-123456789abc
            Duplicate: 87654321-4321-4321-4321-cba987654321
            Form: walk

        Notes:
            - Factory.Create() automatically generates a new GUID
            - Factory type determined by source ClassName (MoStemAllomorph, MoAffixAllomorph, etc.)
            - insert_after=True preserves the original allomorph's position/priority
            - Simple properties copied: Form (MultiString), IsAbstract (bool)
            - Reference properties copied: MorphTypeRA, PhoneEnvRC
            - Allomorphs have no owned objects, so deep parameter has no effect
            - Only duplicates alternate forms, not lexeme forms

        See Also:
            Create, Delete, GetGuid
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(item_or_hvo, "item_or_hvo")

        # Get source allomorph and parent. source.Owner is typed as
        # ICmObject; cast to the concrete owning entry so AlternateFormsOS
        # and LexemeFormOA are reachable and the duplicate actually gets
        # attached (raw .Owner.AlternateFormsOS would orphan the dup).
        source = self._Resolve(item_or_hvo, "MoForm")
        parent = self._GetTypedOwner(source)
        if parent is None:
            raise FP_ParameterError("Allomorph has no owning entry")

        # Determine the factory type based on the source's ClassName
        class_name = source.ClassName
        factory = None

        # PhoneEnvRC is declared on the concrete allomorph interfaces, not
        # on the base IMoForm; cast `source` to whichever concrete type
        # class_name identifies so PhoneEnvRC is reachable below.
        concrete_source = None
        if class_name == "MoStemAllomorph":
            from SIL.LCModel import IMoStemAllomorph, IMoStemAllomorphFactory  # kept for liblcm contract scan

            factory = self.project.project.ServiceLocator.GetService(IMoStemAllomorphFactory)
            concrete_source = concrete(source)
        elif class_name == "MoAffixAllomorph":
            from SIL.LCModel import IMoAffixAllomorph, IMoAffixAllomorphFactory  # kept for liblcm contract scan

            factory = self.project.project.ServiceLocator.GetService(IMoAffixAllomorphFactory)
            concrete_source = concrete(source)
        else:
            # Unrecognized allomorph type - raise error instead of defaulting
            raise FP_ParameterError(
                f"Unrecognized allomorph type: {class_name}. " f"Expected 'MoStemAllomorph' or 'MoAffixAllomorph'."
            )

        # Create new allomorph using factory (auto-generates new GUID)
        with self._TransactionCM("Duplicate allomorph"):
            duplicate = factory.Create()

            # Determine insertion position
            # Note: Allomorphs can be lexeme forms or alternate forms
            if hasattr(parent, "LexemeFormOA") and parent.LexemeFormOA == source:
                # Source is lexeme form - add duplicate as alternate form
                if insert_after:
                    parent.AlternateFormsOS.Insert(0, duplicate)
                else:
                    parent.AlternateFormsOS.Add(duplicate)
            elif hasattr(parent, "AlternateFormsOS"):
                # Source is alternate form
                if insert_after:
                    # Index by HVO (issue #646). AlternateFormsOS can yield bare
                    # interface views whose Python identity differs from source.
                    self._Members(parent, "AlternateFormsOS").insert_after(source, duplicate)
                else:
                    parent.AlternateFormsOS.Add(duplicate)

            # Copy simple MultiString properties (AFTER adding to parent)
            duplicate.Form.CopyAlternatives(source.Form)

            # Copy atomic properties
            duplicate.IsAbstract = bool(source.IsAbstract)

            # Copy Reference Atomic (RA) properties
            duplicate.MorphTypeRA = source.MorphTypeRA

            # Copy Reference Collection (RC) properties
            for env in concrete_source.PhoneEnvRC:
                duplicate.PhoneEnvRC.Add(env)

            return duplicate

    # ------------------------------------------------------------------
    # Orphan cleanup (issue #231 -- lex-lead rulings, slices 1-2)
    # ------------------------------------------------------------------

    @OperationsMethod
    def RemoveOrphaned(self, entry=None, progress=None):
        """
        Remove spurious allomorphs from ``ILexEntry.AlternateFormsOS``.

        Lexeme-form promotion and other entry edits can leave the lexeme-form
        object listed twice: once on ``LexemeFormOA`` and again in
        ``AlternateFormsOS``. Those duplicates are safe to drop from the
        alternates list only -- the lexeme form itself is untouched.

        Cascade deletes and partial saves can also leave **stale** handles in
        ``AlternateFormsOS`` where ``IsValidObject`` is false. Those list
        slots are removed as well (they are not counted as kept alternates).

        A project-wide ``IWfiMorphBundle.MorphRA``-aware unused-allomorph
        sweep (alternates with no interlinear link but still valid objects)
        and the example-sentence / feature-structure gaps in issue #231
        remain out of scope until lex-domain confirms each back-ref set.
        Alternates that are valid but not yet referenced in any text are not
        treated as orphans here.

        Args:
            entry: An ``ILexEntry`` (or HVO) to limit the scan to one entry.
                Pass ``None`` (default) to sweep every entry in the project.
            progress: Optional callback ``progress(current, total)`` invoked
                once per entry scanned. Exceptions from the callback are
                logged and ignored.

        Returns:
            RemoveOrphanedAlternatesResult: ``removed_count``, ``kept_count``,
            ``removed`` (list of ``RemovedAlternateAllomorph``), and
            ``by_entry`` (list of ``EntryAlternateOrphanBreakdown``).

        Raises:
            FP_ReadOnlyError: If the project is not write-enabled.
            FP_ParameterError: If ``entry`` does not resolve to ``ILexEntry``.

        See Also:
            MSAOperations.RemoveOrphaned (issue #206)
        """
        self._EnsureWriteEnabled()

        if entry is not None:
            entries = [self._Resolve(entry, "LexEntry")]
        else:
            entries = list(self.project.ObjectsIn(ILexEntryRepository))

        removed = []
        by_entry = []
        removed_count = 0
        kept_count = 0
        total = len(entries)

        with self._TransactionCM("Remove orphaned alternate allomorphs"):
            for i, entry_obj in enumerate(entries, start=1):
                lexeme = entry_obj.LexemeFormOA
                lexeme_hvo = lexeme.Hvo if lexeme is not None else None

                entry_removed = 0
                entry_kept = 0

                candidates = list(entry_obj.AlternateFormsOS)
                for allo in candidates:
                    if not allo.IsValidObject:
                        entry_obj.AlternateFormsOS.Remove(allo)
                        removed.append(
                            RemovedAlternateAllomorph(
                                entry_obj.Hvo,
                                getattr(allo, "Hvo", 0),
                                getattr(allo, "ClassName", ""),
                                "invalid_stale",
                            )
                        )
                        entry_removed += 1
                        continue

                    if lexeme_hvo is not None and allo.Hvo == lexeme_hvo:
                        self._Members(entry_obj, "AlternateFormsOS").remove(allo)
                        removed.append(
                            RemovedAlternateAllomorph(
                                entry_obj.Hvo,
                                allo.Hvo,
                                allo.ClassName,
                                "duplicate_lexeme",
                            )
                        )
                        entry_removed += 1
                    else:
                        entry_kept += 1

                removed_count += entry_removed
                kept_count += entry_kept
                if entry_removed or entry_kept:
                    by_entry.append(
                        EntryAlternateOrphanBreakdown(
                            entry_obj.Hvo, entry_removed, entry_kept
                        )
                    )

                if progress is not None:
                    try:
                        progress(i, total)
                    except Exception:
                        logger.debug(
                            "RemoveOrphaned: progress callback raised; ignoring.",
                            exc_info=True,
                        )

        logger.info(
            "RemoveOrphaned: removed %d spurious alternate(s), kept %d "
            "alternate(s) across %d entr%s.",
            removed_count,
            kept_count,
            total,
            "y" if total == 1 else "ies",
        )

        return RemoveOrphanedAlternatesResult(
            removed_count, kept_count, removed, by_entry
        )

    # ========== SYNC INTEGRATION METHODS ==========
    #
    # T8 (spec feature-structure-sync-gap, unfiled P0 -- spec.md:655; NO
    # GitHub issue, filing one is an outstanding USER decision, never
    # reference an issue number for this task): adds capture/apply of
    # ``MsEnvFeaturesOA`` (the frozen C1 "MoAffixAllomorph" row in
    # ``FEATURE_STRUC_OWNER_TABLE``, ``Shared/lcm_constants.py``) and
    # fixes two independent, PRE-EXISTING defects verified live first-hand
    # by the lead (same triple shape as T6/T7's #251/#252 fixes):
    #
    #   (i) ``GetSyncableProperties`` previously used ``item`` RAW instead
    #       of routing through the shared resolver -- an HVO int made
    #       every ``hasattr`` gate below False and silently returned
    #       ``{"Form": {}, "MorphTypeRA": None}`` with no raise. Fixed by
    #       resolving ``item`` through the shared resolver first.
    #   (ii) ``__GetAllomorphObject`` (the SHARED resolver used by 11 other
    #        call sites in this module) returned ``self.project.Object(hvo)``
    #        UNCAST -- a bare ``ICmObject``. It now casts to
    #        ``IMoStemAllomorph``/``IMoAffixAllomorph`` by ``ClassName``
    #        and NEVER raises on an unrecognized ``ClassName`` (unlike
    #        ``Duplicate``, which does raise -- that raise is local to
    #        ``Duplicate``; this shared resolver must stay permissive).
    #
    # ``MoAffixAllomorph`` has exactly ONE row in the C1 table (slot=None
    # -- there is no slot ambiguity for the allomorph family, unlike
    # ``MoDerivAffMsa``/``PartOfSpeech``). ``MoStemAllomorph`` has NO row
    # and is deliberately excluded from the C1 table's naming rule;
    # dispatch below is a POSITIVE ``if class_name == "MoAffixAllomorph"``
    # check with no ``else`` and no explicit ``MoStemAllomorph`` guard, so
    # any other ``ClassName`` (including ``MoStemAllomorph``) falls
    # through emitting no feature-struct key and never reaching the
    # resolver -- mirrors ``MSAOperations.GetSyncableProperties``'s
    # out-of-table fallback.

    @OperationsMethod
    def GetSyncableProperties(self, item):
        """
        Get all syncable properties of an allomorph for comparison.

        Args:
            item: The IMoForm object (allomorph), or its HVO (int) --
                resolved and cast via ``_Resolve`` (contract
                C2).

        Returns:
            dict: Dictionary mapping property names to their values:
                - MultiString properties as dicts {ws: text}
                - Atomic properties as simple values
                - Reference Atomic (RA) properties as GUID strings
                - Does NOT include Owning Sequence (OS) properties
                - For a ``MoAffixAllomorph`` ONLY (C1 table row, T8):
                  ``MsEnvFeatures`` / ``MsEnvFeaturesGuid`` -- C4
                  recursive-dict spec of ``MsEnvFeaturesOA`` / str GUID.
                  Emitted only when the owning property is non-None (C6
                  presence, not truthiness); a present-but-empty struct
                  still emits both keys (C4 -- ``_GetFeatureStruc`` never
                  returns ``None`` for a non-None struct). A
                  ``MoStemAllomorph`` (or any other ``ClassName``) emits
                  neither key and never reaches the resolver.

        Example:
            >>> allo = list(project.Allomorphs.GetAll(entry))[0]
            >>> props = project.Allomorphs.GetSyncableProperties(allo)
            >>> print(props['Form'])  # MultiString
            {'en': 'run', 'fr': 'courir'}
            >>> print(props['IsAbstract'])  # Boolean
            True

        Notes:
            - The three ``hasattr`` gates below (``Form``/``IsAbstract``/
              ``MorphTypeRA``) are PRE-EXISTING and deliberately KEPT
              (redundant-but-harmless once ``_Resolve`` casts,
              same allowlist ruling T7 applied to ``POSOperations``).
              ``MsEnvFeaturesOA`` capture is entirely ``.ClassName``-driven
              via ``BaseOperations._ResolveFeatureStrucOwner``/
              ``_GetFeatureStruc`` -- zero ``hasattr`` probes on the
              feature-struct property itself (D5).
        """
        allomorph = self._Resolve(item, "MoForm")
        props = {}

        # MultiString properties
        # Form - the allomorph form in various writing systems
        form_dict = {}
        if hasattr(allomorph, "Form"):
            for ws_def in self.project.WritingSystems.GetAll():
                text = normalize_text(ITsString(allomorph.Form.get_String(ws_def.Handle)).Text)
                if text:
                    form_dict[ws_def.Id] = text
        props["Form"] = form_dict

        # Atomic properties
        # IsAbstract - whether this is an abstract form
        if hasattr(allomorph, "IsAbstract"):
            props["IsAbstract"] = allomorph.IsAbstract

        # Reference Atomic (RA) properties
        # MorphTypeRA - morpheme type (prefix, suffix, stem, etc.)
        if hasattr(allomorph, "MorphTypeRA") and allomorph.MorphTypeRA:
            props["MorphTypeRA"] = str(allomorph.MorphTypeRA.Guid)
        else:
            props["MorphTypeRA"] = None

        # Feature-struct property (C1 "MoAffixAllomorph" table row, T8).
        # Positive ClassName dispatch only -- MoStemAllomorph has NO row
        # in FEATURE_STRUC_OWNER_TABLE and carries no MsEnvFeaturesOA
        # property at all (lead ruling R16-1); any other ClassName falls
        # through emitting no feature key and never reaching the resolver.
        if allomorph.ClassName == "MoAffixAllomorph":
            self.__CaptureFeatureStrucProp(props, allomorph, None, "MsEnvFeatures")

        return props

    @OperationsMethod
    def ApplySyncableProperties(self, item, props, ws_map=None, fill_gaps=False):
        """
        Apply syncable properties (from GetSyncableProperties) onto an
        allomorph.

        Handles the single C1 "MoAffixAllomorph" feature-struct key-pair
        (``MsEnvFeatures``/``MsEnvFeaturesGuid``) directly; everything
        else in ``props`` (the pre-existing ``Form``/``IsAbstract``/
        ``MorphTypeRA`` shape) is delegated to
        ``BaseOperations.ApplySyncableProperties`` unchanged.

        Args:
            item: Target allomorph (already created + owned + GUID-
                assigned by the caller), or its HVO (int) -- resolved and
                cast via ``_Resolve`` (C2).
            props: dict produced by GetSyncableProperties (or built by a
                caller following the same shape).
            ws_map: Optional source->target writing-system Id mapping,
                passed through to the base loop.
            fill_gaps: Passed through to the base loop.

        Raises:
            FP_ParameterError: If ``item`` is None, ``props`` is not a
                dict, or (C7) the ``MsEnvFeatures``/``MsEnvFeaturesGuid``
                spec references a feature, value, or feature-structure-
                type GUID that does not exist in the target project --
                naming the unresolved GUID.

        Notes:
            - The two feature-struct keys are POPPED out of ``props``
              (via a filtered copy) BEFORE calling ``super()`` (C6):
              ``BaseOperations._apply_props_loop`` dispatches on
              ``isinstance(value, dict)`` and would otherwise route a C4
              dict into the multi-writing-system multistring path and
              silently drop it.
            - Gates on KEY PRESENCE, never truthiness (C6): a present-
              but-empty feature structure (``MsEnvFeaturesGuid`` set,
              ``MsEnvFeatures`` absent/``{}``) is a real, empty-but-
              attached ``IFsFeatStruc`` on the source and must still
              create/attach an empty struct on the target.
            - Positive ``ClassName`` dispatch only (mirrors capture): the
              feature-struct branch runs ONLY when
              ``allomorph.ClassName == "MoAffixAllomorph"``; any other
              ``ClassName`` (including ``MoStemAllomorph``) never reaches
              the resolver.
        """
        if item is None:
            raise FP_ParameterError("ApplySyncableProperties: item is None")
        if not isinstance(props, dict):
            raise FP_ParameterError(
                f"ApplySyncableProperties: props must be a dict, got "
                f"{type(props).__name__}"
            )

        allomorph = self._Resolve(item, "MoForm")

        # Pop the feature-struct key-pair out of props BEFORE calling
        # super() (C6) -- BaseOperations._apply_props_loop dispatches a
        # dict value into the multistring path and would drop a C4 dict
        # silently at that layer instead of raising.
        base_props = {
            k: v for k, v in props.items() if k not in self.__FEATURE_STRUC_KEYS
        }
        super().ApplySyncableProperties(allomorph, base_props, ws_map, fill_gaps=fill_gaps)

        if allomorph.ClassName == "MoAffixAllomorph":
            self.__ApplyFeatureStrucProp(allomorph, None, "MsEnvFeatures", props)

    # ------------------------------------------------------------------
    # Feature-struct sync internals (T8)
    # ------------------------------------------------------------------

    # The single props key-pair handled directly by ApplySyncableProperties's
    # feature-struct branch -- must be excluded from the base-loop
    # pass-through (C6). Kept as one tuple so the pop-filter and any
    # future audit share a single source of truth.
    __FEATURE_STRUC_KEYS = (
        "MsEnvFeatures", "MsEnvFeaturesGuid",
    )

    def __CaptureFeatureStrucProp(self, props, allomorph, slot, key):
        """
        Capture the C1 "MoAffixAllomorph" feature-struct row into
        ``props``, in place.

        Args:
            props: The dict being built by GetSyncableProperties;
                mutated in place.
            allomorph: The allomorph object (already resolved via
                ``_Resolve``, and already confirmed by the
                caller to be a ``MoAffixAllomorph``).
            slot: ``None`` -- the "MoAffixAllomorph" C1 row has exactly
                one entry (unlike ``MoDerivAffMsa``/``PartOfSpeech``),
                so ``slot`` is always ``None``; passed straight through
                to ``_ResolveFeatureStrucOwner`` (C1) for symmetry with
                the sibling capture helpers.
            key: The props key stem (``"MsEnvFeatures"``) -- the C1
                table's props-key column. ``f"{key}Guid"`` is the sibling
                GUID key.

        Notes:
            - Delegates the owner/property resolution entirely to
              ``BaseOperations._ResolveFeatureStrucOwner`` -- no
              ``hasattr`` probe, no local cast.
            - Only emits keys when the owning property is non-None (a
              present-but-empty struct still emits both keys, since
              ``_GetFeatureStruc`` never returns ``None`` for a non-None
              struct -- C4). A null owning property emits neither key,
              which is the PRESENCE gate C6 requires on the apply side.
        """
        concrete_owner, prop_name = self._ResolveFeatureStrucOwner(allomorph, slot=slot)
        struct = getattr(concrete_owner, prop_name)
        if struct is not None:
            props[key] = self._GetFeatureStruc(struct)
            props[f"{key}Guid"] = str(struct.Guid)

    def __ApplyFeatureStrucProp(self, allomorph, slot, key, props):
        """
        Apply the C1 "MoAffixAllomorph" feature-struct row from ``props``
        onto ``allomorph``, if present.

        Args:
            allomorph: The allomorph object (already resolved via
                ``_Resolve``, and already confirmed by the
                caller to be a ``MoAffixAllomorph``).
            slot: ``None`` (see ``__CaptureFeatureStrucProp``).
            key: The props key stem (``"MsEnvFeatures"``).
            props: The ORIGINAL (unfiltered) props dict passed to
                ``ApplySyncableProperties`` -- read-only here.

        Notes:
            - Gates on KEY PRESENCE, never truthiness (C6):
              ``if key in props or guid_key in props`` -- a present-but-
              empty source struct carries ``MsEnvFeaturesGuid`` with
              ``MsEnvFeatures`` absent (or ``{}``), and must still
              create/attach an empty target struct, not be skipped as
              "source has none".
            - ``on_unresolved="raise"`` unconditionally (C7): an
              unresolvable feature/value/type GUID must never be
              silently dropped for an allomorph sync.
        """
        guid_key = f"{key}Guid"
        if key in props or guid_key in props:
            concrete_owner, prop_name = self._ResolveFeatureStrucOwner(
                allomorph, slot=slot
            )
            spec = props.get(key) or {}
            struct_guid = props.get(guid_key)
            self._ApplyFeatureStruc(
                concrete_owner,
                prop_name,
                spec,
                struct_guid=struct_guid,
                on_unresolved="raise",
                label=f"Allomorph ({allomorph.ClassName}, {prop_name})",
            )

    @OperationsMethod
    def CompareTo(self, item1, item2, ops1=None, ops2=None):
        """
        Compare two allomorphs and return their differences.

        Args:
            item1: The first IMoForm object.
            item2: The second IMoForm object.
            ops1: Optional AllomorphOperations instance for item1 (for cross-project comparison).
                 If None, uses self.
            ops2: Optional AllomorphOperations instance for item2 (for cross-project comparison).
                 If None, uses self.

        Returns:
            tuple: (is_different, differences_dict) where:
                - is_different: True if items differ, False otherwise
                - differences_dict: Maps property names to (value1, value2) tuples for differing properties

        Example:
            >>> allo1 = list(project1.Allomorphs.GetAll(entry1))[0]
            >>> allo2 = list(project2.Allomorphs.GetAll(entry2))[0]
            >>> is_diff, diffs = project1.Allomorphs.CompareTo(allo1, allo2,
            ...                                                  project1.Allomorphs,
            ...                                                  project2.Allomorphs)
            >>> if is_diff:
            ...     for prop, (val1, val2) in diffs.items():
            ...         print(f"{prop}: {val1} -> {val2}")
        """
        # Use provided ops or default to self
        ops1 = ops1 or self
        ops2 = ops2 or self

        # Get syncable properties from both items
        props1 = ops1.GetSyncableProperties(item1)
        props2 = ops2.GetSyncableProperties(item2)

        differences = {}

        # Compare all properties
        all_keys = set(props1.keys()) | set(props2.keys())
        for key in all_keys:
            val1 = props1.get(key)
            val2 = props2.get(key)

            # Handle MultiString comparison (dict comparison)
            if isinstance(val1, dict) and isinstance(val2, dict):
                if val1 != val2:
                    differences[key] = (val1, val2)
            # Handle None values
            elif val1 != val2:
                differences[key] = (val1, val2)

        is_different = len(differences) > 0
        return is_different, differences

    @OperationsMethod
    def GetForm(self, allomorph_or_hvo, wsHandle=None):
        """
        Get the form (text) of an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            wsHandle: Optional writing system handle. Defaults to vernacular WS.

        Returns:
            str: The allomorph form, or empty string if not set.

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     form = allomorphOps.GetForm(allomorphs[0])
            ...     print(form)
            walk

            >>> # Get form in specific writing system
            >>> form_ipa = allomorphOps.GetForm(allomorphs[0],
            ...                                  project.WSHandle('en-fonipa'))
            >>> print(form_ipa)
            wɔk

        Notes:
            - Returns empty string if form not set in specified writing system
            - Use different writing systems for pronunciation variants

        See Also:
            SetForm, GetAll
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        wsHandle = self.__WSHandle(wsHandle)

        form = ITsString(allomorph.Form.get_String(wsHandle)).Text
        return self._NormalizeMultiString(form)

    @OperationsMethod
    def SetForm(self, allomorph_or_hvo, form, wsHandle=None):
        """
        Set the form (text) of an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            form (str): The new allomorph form.
            wsHandle: Optional writing system handle. Defaults to vernacular WS.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or form is None.
            FP_ParameterError: If form is empty.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     allomorphOps.SetForm(allomorphs[0], "walked")
            ...     print(allomorphOps.GetForm(allomorphs[0]))
            walked

            >>> # Set IPA pronunciation
            >>> allomorphOps.SetForm(allomorphs[0], "wɔkt",
            ...                      project.WSHandle('en-fonipa'))

        Notes:
            - Changing the form affects all analyses using this allomorph
            - Parser may need to be rerun after form changes
            - Use different writing systems for different representations

        See Also:
            GetForm, Create
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(form, "form")

        self._ValidateStringNotEmpty(form, "form")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        wsHandle = self.__WSHandle(wsHandle)

        mkstr = TsStringUtils.MakeString(form, wsHandle)

        with self._TransactionCM(f"Set allomorph form '{form}'"):
            allomorph.Form.set_String(wsHandle, mkstr)

    @OperationsMethod
    def SetFormAudio(self, allomorph_or_hvo, file_path, wsHandle=None):
        """
        Set an audio recording for an allomorph's Form field.

        This is a convenience method for working with audio writing systems.
        The audio file is embedded as a file path reference in the Form field
        for an audio writing system (e.g., en-Zxxx-x-audio).

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            file_path: Path to audio file. This should be either:
                      - A path within LinkedFiles (e.g., "LinkedFiles/AudioVisual/audio.wav")
                      - An external path (will be copied to LinkedFiles automatically)
            wsHandle: Optional audio writing system handle. If None, uses the first
                     audio writing system found in the project.

        Returns:
            str: The internal path where the audio file was stored (relative to project).

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or file_path is None.
            FP_ParameterError: If no audio writing system is available, or if the
                              wsHandle provided is not an audio writing system.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorph = list(allomorphOps.GetAll(entry))[0]
            >>>
            >>> # Set audio from external file (will be copied to LinkedFiles)
            >>> audio_path = allomorphOps.SetFormAudio(
            ...     allomorph,
            ...     "/path/to/recordings/pronunciation.wav"
            ... )
            >>> print(f"Audio stored at: {audio_path}")
            LinkedFiles/AudioVisual/pronunciation.wav

            >>> # Set audio with specific audio writing system
            >>> audio_ws = project.WSHandle('en-Zxxx-x-audio')
            >>> allomorphOps.SetFormAudio(allomorph, "/path/to/audio.wav", audio_ws)

        Notes:
            - Audio writing systems use the Zxxx script code (ISO 15924 for "no written form")
            - Tag format: {lang}-Zxxx-x-audio (e.g., "en-Zxxx-x-audio")
            - The audio WS must already exist in the project (create it in FLEx UI first)
            - If file_path is external, it will be copied to LinkedFiles/AudioVisual
            - The file path is embedded as an ORC (Object Replacement Character) reference
            - FLEx will display this as a playable audio control in the UI
            - This is different from attaching media files via MediaFilesOS

        See Also:
            GetFormAudio, SetForm, project.SetAudioPath, project.IsAudioWritingSystem
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(file_path, "file_path")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        # Find or validate audio writing system
        if wsHandle is None:
            # Auto-detect first audio WS
            for ws_def in self.project.WritingSystems.GetAll():
                if self.project.IsAudioWritingSystem(ws_def.Handle):
                    wsHandle = ws_def.Handle
                    break

            if wsHandle is None:
                raise FP_ParameterError(
                    "No audio writing system found in project. " "Create one in FLEx first (e.g., en-Zxxx-x-audio)"
                )
        else:
            # Validate that provided WS is audio
            if not self.project.IsAudioWritingSystem(wsHandle):
                raise FP_ParameterError(
                    "The provided writing system is not an audio writing system. "
                    "Use project.IsAudioWritingSystem() to check."
                )

        # Determine if we need to copy the file to LinkedFiles
        import os

        internal_path = file_path

        # If file_path is an external file (not already in LinkedFiles)
        if os.path.isabs(file_path) or not file_path.startswith("LinkedFiles"):
            # Copy file to project using Media operations
            try:
                from ..Shared.MediaOperations import MediaOperations

                media_ops = MediaOperations(self.project)

                # Copy file to LinkedFiles/AudioVisual
                media_file = media_ops.CopyToProject(file_path, internal_subdir="AudioVisual")
                internal_path = media_ops.GetInternalPath(media_file)
            except Exception as e:
                # If Media operations fail, just use the path as-is
                logger.warning(f"Could not copy audio file to LinkedFiles: {e}")
                internal_path = file_path

        # Set audio path in Form field
        self.project.SetAudioPath(allomorph.Form, wsHandle, internal_path)

        return internal_path

    @OperationsMethod
    def GetFormAudio(self, allomorph_or_hvo, wsHandle=None):
        """
        Get the audio file path from an allomorph's Form field.

        This is a convenience method for extracting audio file references from
        audio writing system fields.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            wsHandle: Optional audio writing system handle. If None, uses the first
                     audio writing system found in the project.

        Returns:
            str: Path to audio file (relative to project root), or None if no audio is set.

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorph = list(allomorphOps.GetAll(entry))[0]
            >>>
            >>> # Get audio file path
            >>> audio_path = allomorphOps.GetFormAudio(allomorph)
            >>> if audio_path:
            ...     print(f"Audio file: {audio_path}")
            ...     # Construct full path if needed
            ...     import os
            ...     full_path = os.path.join(
            ...         project.GetLinkedFilesDir(),
            ...         audio_path.replace("LinkedFiles/", "")
            ...     )
            ...     print(f"Full path: {full_path}")
            ... else:
            ...     print("No audio recording")
            Audio file: LinkedFiles/AudioVisual/pronunciation.wav

            >>> # Get audio with specific writing system
            >>> audio_ws = project.WSHandle('en-Zxxx-x-audio')
            >>> audio_path = allomorphOps.GetFormAudio(allomorph, audio_ws)

        Notes:
            - Returns None if no audio writing system is found in the project
            - Returns None if the specified writing system has no audio data
            - The returned path is relative to the project root
            - Use project.GetLinkedFilesDir() to construct absolute paths
            - Audio must have been set using SetFormAudio() or project.SetAudioPath()
            - This only retrieves the file path; it doesn't play the audio

        See Also:
            SetFormAudio, GetForm, project.GetAudioPath, project.IsAudioWritingSystem
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        # Find audio writing system if not provided
        if wsHandle is None:
            for ws_def in self.project.WritingSystems.GetAll():
                if self.project.IsAudioWritingSystem(ws_def.Handle):
                    wsHandle = ws_def.Handle
                    break

            if wsHandle is None:
                # No audio WS in project
                return None

        # Get audio path from Form field
        try:
            return self.project.GetAudioPath(allomorph.Form, wsHandle)
        except FP_ParameterError:
            # Not an audio writing system
            return None

    @OperationsMethod
    def GetMorphType(self, allomorph_or_hvo):
        """
        Get the morpheme type of an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.

        Returns:
            IMoMorphType: The morpheme type (stem, prefix, suffix, etc.).

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     morphType = allomorphOps.GetMorphType(allomorphs[0])
            ...     # Get type name via the shared wrapper (issue #583)
            ...     type_name = project.LexEntry.GetMorphTypeName(morphType)
            ...     print(type_name)
            stem

        Notes:
            - Morpheme types include: stem, root, bound root, prefix, suffix,
              infix, circumfix, clitic, proclitic, enclitic, simulfix, etc.
            - Type determines parsing behavior and template slots
            - Returns the IMoMorphType object which can be queried for details
            - Use LexEntryOperations.GetMorphTypeName(morphType) for the
              display name (the IMoMorphType objects are shared)

        See Also:
            SetMorphType, Create, LexEntryOperations.GetMorphTypeName
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        return allomorph.MorphTypeRA

    @OperationsMethod
    def SetMorphType(self, allomorph_or_hvo, morphType):
        """
        Set the morpheme type of an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            morphType: The new morpheme type (IMoMorphType object).

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or morphType is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     # Get a different morph type
            ...     morphTypes = project.LexEntry.GetAvailableMorphTypes()
            ...     prefix_type = next(mt for name, mt, is_stem in morphTypes
            ...                        if not is_stem and "prefix" in name.lower())
            ...     allomorphOps.SetMorphType(allomorphs[0], prefix_type)

        Notes:
            - Changing type affects parsing and morphological analysis
            - Incompatible changes may require template updates
            - Parser should be rerun after type changes

        See Also:
            GetMorphType, Create
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(morphType, "morphType")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        with self._TransactionCM("Set allomorph morph type"):
            allomorph.MorphTypeRA = morphType

    @OperationsMethod
    def GetIsAbstract(self, allomorph_or_hvo):
        """
        Check whether an allomorph is an abstract underlying form.

        FLEx marks abstract underlying forms with the "Abstract form"
        checkbox; they matter for parser work.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO. Accepts a lexeme
                form (``entry.LexemeFormOA``), an alternate form, an HVO
                int, or an ``Allomorph`` wrapper from ``GetAll()``.

        Returns:
            bool: True if this is an abstract form, False otherwise.

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     print(allomorphOps.GetIsAbstract(allomorphs[0]))
            False

        Notes:
            - Works for the lexeme form as well as alternate forms.
            - This is NOT a counterpart to the deprecated
              ``LexEntry.DoNotUseForParsing``; recipes should not rely on
              ``DoNotUseForParsing``.

        See Also:
            SetIsAbstract, GetSyncableProperties
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        return bool(allomorph.IsAbstract)

    @OperationsMethod
    def SetIsAbstract(self, allomorph_or_hvo, value):
        """
        Set whether an allomorph is an abstract underlying form.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO. Accepts a lexeme
                form (``entry.LexemeFormOA``), an alternate form, an HVO
                int, or an ``Allomorph`` wrapper from ``GetAll()``.
            value (bool): True to mark as abstract, False to clear.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or value is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     allomorphOps.SetIsAbstract(allomorphs[0], True)
            ...     print(allomorphOps.GetIsAbstract(allomorphs[0]))
            True

        Notes:
            - Works for the lexeme form as well as alternate forms.

        See Also:
            GetIsAbstract, GetSyncableProperties
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(value, "value")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        with self._TransactionCM("Set allomorph abstract flag"):
            allomorph.IsAbstract = bool(value)

    @OperationsMethod
    def GetPhoneEnv(self, allomorph_or_hvo):
        """
        Get the phonological environments for an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.

        Returns:
            list: List of IPhEnvironment objects (empty list if none).

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     envs = allomorphOps.GetPhoneEnv(allomorphs[0])
            ...     for env in envs:
            ...         wsHandle = project.GetDefaultAnalysisWSHandle()
            ...         name = ITsString(env.Name.get_String(wsHandle)).Text
            ...         print(f"Environment: {name}")
            Environment: After voiceless consonant

        Notes:
            - Phonological environments define distribution of allomorphs
            - Empty list means allomorph appears in all contexts
            - Multiple environments are OR'd (any match allows allomorph)
            - Used by the parser to select appropriate allomorph

        See Also:
            AddPhoneEnv, RemovePhoneEnv
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        return list(allomorph.PhoneEnvRC)

    @OperationsMethod
    def AddPhoneEnv(self, allomorph_or_hvo, env_or_hvo):
        """
        Add a phonological environment to an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            env_or_hvo: The IPhEnvironment object or HVO to add.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or env_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> envs = list(project.Environments.GetAll())
            >>> if allomorphs and envs:
            ...     allomorphOps.AddPhoneEnv(allomorphs[0], envs[0])

            >>> # Define that "-es" appears after sibilants
            >>> # (assuming you have created the environment)
            >>> sibilant_env = list(project.Environments.GetAll())[0]
            >>> allomorphOps.AddPhoneEnv(allomorphs[0], sibilant_env)

        Notes:
            - Multiple environments can be added (OR logic)
            - If environment already exists in the list, it's still added
              (duplicates are allowed but not recommended)
            - Environments guide parser in selecting appropriate allomorph

        See Also:
            GetPhoneEnv, RemovePhoneEnv
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(env_or_hvo, "env_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        env = self._Resolve(env_or_hvo, "PhEnvironment")

        with self._TransactionCM("Add phonological environment"):
            allomorph.PhoneEnvRC.Add(env)

    @OperationsMethod
    def RemovePhoneEnv(self, allomorph_or_hvo, env_or_hvo):
        """
        Remove a phonological environment from an allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object or HVO.
            env_or_hvo: The IPhEnvironment object or HVO to remove.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allomorph_or_hvo or env_or_hvo is None.

        Example:
            >>> allomorphOps = AllomorphOperations(project)
            >>> entry = project.LexiconAllEntries()[0]
            >>> allomorphs = list(allomorphOps.GetAll(entry))
            >>> if allomorphs:
            ...     envs = allomorphOps.GetPhoneEnv(allomorphs[0])
            ...     if envs:
            ...         # Remove the first environment
            ...         allomorphOps.RemovePhoneEnv(allomorphs[0], envs[0])

        Notes:
            - If environment not in list, this is a no-op (no error)
            - Removing all environments means allomorph appears in all contexts
            - Parser behavior changes when environments are modified

        See Also:
            GetPhoneEnv, AddPhoneEnv
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        self._ValidateParam(env_or_hvo, "env_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        env = self._Resolve(env_or_hvo, "PhEnvironment")

        # issue #740: PhoneEnvRC iteration can yield bare interface views;
        # locate the RC member by Hvo rather than Python ``in`` / identity.
        target_hvo = int(env.Hvo)
        members = self._Members(allomorph, "PhoneEnvRC")
        member_to_remove = members.get(target_hvo)

        if member_to_remove is not None:
            with self._TransactionCM("Remove phonological environment"):
                members.remove(member_to_remove)

    # --- Inflection class membership (issue #581, corrected by #830) ---
    #
    # The LCM field InflectionClassesRC lives on IMoAffixForm (implemented
    # by MoAffixAllomorph and MoAffixProcess), NOT on IMoStemAllomorph.
    # ``_Resolve`` casts each allomorph to its own concrete interface
    # (MoAffixProcess included); these three methods additionally check
    # that it is an affix form.

    _AFFIX_FORM_CLASSNAMES = ("MoAffixAllomorph", "MoAffixProcess")

    def __AsAffixForm(self, allomorph):
        """Return ``IMoAffixForm(allomorph)`` for affix forms, else None."""
        if getattr(allomorph, "ClassName", None) in self._AFFIX_FORM_CLASSNAMES:
            return concrete(allomorph)
        return None

    def __RequireAffixForm(self, allomorph, method_name):
        """Cast to IMoAffixForm or raise FP_ParameterError (mutators)."""
        class_name = getattr(allomorph, "ClassName", type(allomorph).__name__)
        affix_form = self.__AsAffixForm(allomorph)
        if affix_form is not None:
            return affix_form
        if class_name == "MoStemAllomorph":
            raise FP_ParameterError(
                f"{method_name}: stem allomorphs (MoStemAllomorph) have no "
                "inflection-class field. A stem's inflection class is set "
                "on its MSA: use project.MSA.SetInflectionClass(msa, "
                "infl_class)."
            )
        raise FP_ParameterError(
            f"{method_name} requires a MoAffixAllomorph or MoAffixProcess; "
            f"got {class_name}"
        )

    @OperationsMethod
    def GetInflectionClasses(self, allo_or_hvo):
        """
        Get the inflection classes an affix allomorph is restricted to.

        Reads ``IMoAffixForm.InflectionClassesRC`` (LCM field
        ``MoAffixForm.InflectionClasses``): the inflection classes to which
        an affix allomorph applies, e.g. Spanish ``-ar`` / ``-er`` / ``-ir``
        verb classes. The field exists on ``MoAffixAllomorph`` and
        ``MoAffixProcess`` only (MoAffixProcess handling is offline-tested
        only; no live fixture contains one).

        Args:
            allo_or_hvo: The allomorph object or HVO.

        Returns:
            list: List of IMoInflClass objects -- [] when the allomorph is
            not an affix form (e.g. a stem allomorph, which has no such
            field) or when no inflection classes are set. Never raises on
            the wrong ClassName (established read idiom in this file).

        Raises:
            FP_NullParameterError: If allo_or_hvo is None.

        Example:
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> classes = project.Allomorphs.GetInflectionClasses(allomorphs[0])
            >>> for ic in classes:
            ...     print(project.InflectionFeatures.InflectionClassGetName(ic))
            Strong Verbs

        Notes:
            - A stem's inflection class is not stored on the stem allomorph;
              it is ``InflectionClassRA`` on the stem MSA (see
              ``project.MSA.SetInflectionClass``).
            - ``MoAffixProcess`` is handled the same way, but no surveyed
              project has populated data for it (offline-tested only; no
              live fixture contains one).

        See Also:
            AddInflectionClass, RemoveInflectionClass, GetStemName
        """
        self._ValidateParam(allo_or_hvo, "allo_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")

        affix_form = self.__AsAffixForm(allomorph)
        if affix_form is None:
            return []
        rc = getattr(affix_form, "InflectionClassesRC", None)
        return list(rc) if rc is not None else []

    @OperationsMethod
    def AddInflectionClass(self, allo_or_hvo, infl_class_or_hvo):
        """
        Add an inflection class to an affix allomorph's restriction set.

        Writes ``IMoAffixForm.InflectionClassesRC`` (LCM field
        ``MoAffixForm.InflectionClasses``), implemented by
        ``MoAffixAllomorph`` and ``MoAffixProcess`` (MoAffixProcess is
        offline-tested only; no live fixture contains one).

        Args:
            allo_or_hvo: The affix allomorph object or HVO.
            infl_class_or_hvo: The IMoInflClass object or HVO to add.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allo_or_hvo or infl_class_or_hvo is None.
            FP_ParameterError: If the allomorph is a stem allomorph (no
                inflection-class field; use ``project.MSA.SetInflectionClass``
                on its MSA), is any other class, or if infl_class_or_hvo is
                not an IMoInflClass.

        Example:
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> verb = project.POS.Find("Verb")
            >>> strong = project.POS.GetInflectionClasses(verb)[0]
            >>> project.Allomorphs.AddInflectionClass(allomorphs[0], strong)

        Notes:
            - Idempotent by HVO: a redundant add is a no-op. The membership
              test stays outside the transaction so no empty named undo
              entry is created (same D5 rationale as ``RemovePhoneEnv``).
            - Stem allomorphs are rejected (FP_ParameterError) rather than
              silently ignored.
            - ``MoAffixProcess`` is handled but no surveyed project has
              populated data for it (offline-tested only; no live fixture
              contains one).

        See Also:
            GetInflectionClasses, RemoveInflectionClass
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allo_or_hvo, "allo_or_hvo")
        self._ValidateParam(infl_class_or_hvo, "infl_class_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")
        affix_form = self.__RequireAffixForm(allomorph, "AddInflectionClass")

        infl_class = self._Resolve(infl_class_or_hvo, "MoInflClass")
        if getattr(infl_class, "ClassName", None) != "MoInflClass":
            raise FP_ParameterError(
                "infl_class_or_hvo must be an IMoInflClass or its HVO; got "
                f"{getattr(infl_class, 'ClassName', type(infl_class).__name__)}"
            )

        # issue #740: InflectionClassesRC can yield bare interface views; compare
        # Hvo rather than Python ``in`` on Add (D5 no-op stays outside bracket).
        target_hvo = int(infl_class.Hvo)
        if not self._Members(affix_form, "InflectionClassesRC").contains(target_hvo):
            with self._TransactionCM("Add inflection class"):
                affix_form.InflectionClassesRC.Add(infl_class)

    @OperationsMethod
    def RemoveInflectionClass(self, allo_or_hvo, infl_class_or_hvo):
        """
        Remove an inflection class from an affix allomorph's restriction set.

        Writes ``IMoAffixForm.InflectionClassesRC`` (LCM field
        ``MoAffixForm.InflectionClasses``), implemented by
        ``MoAffixAllomorph`` and ``MoAffixProcess`` (MoAffixProcess is
        offline-tested only; no live fixture contains one).

        Args:
            allo_or_hvo: The affix allomorph object or HVO.
            infl_class_or_hvo: The IMoInflClass object or HVO to remove.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allo_or_hvo or infl_class_or_hvo is None.
            FP_ParameterError: If the allomorph is a stem allomorph (no
                inflection-class field; use ``project.MSA.SetInflectionClass``
                on its MSA), is any other class, or if infl_class_or_hvo is
                not an IMoInflClass.

        Example:
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> classes = project.Allomorphs.GetInflectionClasses(allomorphs[0])
            >>> if classes:
            ...     project.Allomorphs.RemoveInflectionClass(allomorphs[0], classes[0])

        Notes:
            - If the class is not present, this is a no-op (no error and
              no empty undo entry), mirroring ``RemovePhoneEnv``.
            - Stem allomorphs are rejected (FP_ParameterError), as in
              ``AddInflectionClass``.

        See Also:
            GetInflectionClasses, AddInflectionClass
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allo_or_hvo, "allo_or_hvo")
        self._ValidateParam(infl_class_or_hvo, "infl_class_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")
        affix_form = self.__RequireAffixForm(allomorph, "RemoveInflectionClass")

        infl_class = self._Resolve(infl_class_or_hvo, "MoInflClass")
        if getattr(infl_class, "ClassName", None) != "MoInflClass":
            raise FP_ParameterError(
                "infl_class_or_hvo must be an IMoInflClass or its HVO; got "
                f"{getattr(infl_class, 'ClassName', type(infl_class).__name__)}"
            )

        # issue #740: locate InflectionClassesRC member by Hvo, then Remove(linked).
        target_hvo = int(infl_class.Hvo)
        members = self._Members(affix_form, "InflectionClassesRC")
        member_to_remove = members.get(target_hvo)

        if member_to_remove is not None:
            with self._TransactionCM("Remove inflection class"):
                members.remove(member_to_remove)

    # --- Required features (MsEnvFeaturesOA, issue #581) ---

    @OperationsMethod
    def GetRequiredFeatures(self, allo_or_hvo):
        """
        Get the required inflection features of an affix allomorph.

        Reads ``IMoAffixAllomorph.MsEnvFeaturesOA`` and converts it to the
        public ``MakeFeatStruc`` spec shape -- the round-trip contract
        ``MSAOperations`` documents for its own feature getters (issue
        #544): the returned dict can be passed straight back to
        ``project.InflectionFeatures.MakeFeatStruc(...)`` or to
        ``SetRequiredFeatures``.

        Args:
            allo_or_hvo: The allomorph object or HVO.

        Returns:
            dict | None: None when the allomorph is not a
            MoAffixAllomorph, or when no feature structure is set. {}
            when a structure is present but empty. Otherwise a recursive
            GUID-keyed dict: ``{feature_guid: value_guid | {nested}}``.
            Never raises on the wrong ClassName (established read idiom
            in this file).

        Raises:
            FP_NullParameterError: If allo_or_hvo is None.

        Example:
            >>> entry = project.LexEntry.Find("-s")
            >>> affix = project.Allomorphs.GetAll(entry)[0]
            >>> spec = project.Allomorphs.GetRequiredFeatures(affix)
            >>> if spec is None:
            ...     print("no required features")
            ... else:
            ...     print(project.InflectionFeatures.DescribeFeatStruc(spec))
            [number: plural]

        Notes:
            - Stem allomorphs (MoStemAllomorph) carry no MsEnvFeaturesOA;
              they always yield None here, never an exception.
            - The conversion is shared with MSAOperations via
              ``Shared.feature_struc_utils.c4_to_feat_struc_spec``: the C4
              ``TypeGuid`` envelope and nested ``"Guid"`` identities are
              dropped, so a fresh ``MakeFeatStruc`` call mints new structs
              rather than targeting existing ones.

        See Also:
            SetRequiredFeatures, InflectionFeatureOperations.MakeFeatStruc,
            InflectionFeatureOperations.DescribeFeatStruc
        """
        self._ValidateParam(allo_or_hvo, "allo_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")

        if getattr(allomorph, "ClassName", None) != "MoAffixAllomorph":
            return None

        concrete_owner, prop_name = self._ResolveFeatureStrucOwner(allomorph)
        struct = getattr(concrete_owner, prop_name)
        return c4_to_feat_struc_spec(self._GetFeatureStruc(struct))

    @OperationsMethod
    def SetRequiredFeatures(self, allo_or_hvo, spec, struct_guid=None):
        """
        Set (replace) the required inflection features of an affix allomorph.

        Writes ``IMoAffixAllomorph.MsEnvFeaturesOA``. ``spec`` uses the
        PUBLIC ``MakeFeatStruc`` shape -- exactly what
        ``GetRequiredFeatures`` returns -- not the C4 sync-wire shape.

        Args:
            allo_or_hvo: The affix allomorph object or HVO.
            spec: ``{feature_guid: value_guid | {nested spec}}`` with
                string GUID keys, as returned by ``GetRequiredFeatures``.
                ``{}`` attaches a present-but-empty structure.
            struct_guid: Optional string GUID preserved as the new
                top-level ``IFsFeatStruc``'s identity (round-trip / sync
                scenario). None mints a fresh GUID.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allo_or_hvo or spec is None.
            FP_ParameterError: If the allomorph is not a MoAffixAllomorph;
                if spec is not a dict, has non-string keys, or has values
                that are neither GUID strings nor nested dicts; if any
                feature/value GUID does not resolve in this project; or if
                struct_guid is not None and not a GUID string.

        Example:
            >>> entry = project.LexEntry.Find("-s")
            >>> affix = project.Allomorphs.GetAll(entry)[0]
            >>> number = project.InflectionFeatures.Find("number")
            >>> plural = project.InflectionFeatures.FeatureGetValues(number)[0]
            >>> spec = {str(number.Guid): str(plural.Guid)}
            >>> project.Allomorphs.SetRequiredFeatures(affix, spec)
            >>> # Round-trip: read back exactly what was written
            >>> assert project.Allomorphs.GetRequiredFeatures(affix) == spec

        Notes:
            - REPLACE semantics: any existing MsEnvFeaturesOA structure is
              dropped first, so the allomorph ends up with exactly
              ``spec`` -- unlike ``_ApplyFeatureStruc``'s additive sync
              behavior, ``SetRequiredFeatures(allo, {})`` clears.
            - Shape mapping (the wire-vs-public distinction): ``spec`` is
              re-enveloped with
              ``Shared.feature_struc_utils.feat_struc_spec_to_c4`` into
              the ``{"TypeGuid": None, "specs": {...}}`` envelope that
              ``BaseOperations._ApplyFeatureStruc``'s C4 branch expects,
              then applied with ``on_unresolved="raise"``. ``TypeGuid``
              is None because the public shape carries no struct-type
              information (the getter drops it); nested levels carry no
              ``"Guid"``, so nested structs are always freshly minted.
              ``struct_guid`` is honored ONLY for the top-level struct
              (via ``_CreateWithGuid``) -- it cannot be read out of
              ``spec`` because the getter deliberately drops it.
            - Every feature/value GUID is resolved BEFORE any mutation,
              so an unresolvable GUID raises without touching the
              allomorph (validate-before-mutate, D5).

        See Also:
            GetRequiredFeatures, InflectionFeatureOperations.MakeFeatStruc
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allo_or_hvo, "allo_or_hvo")
        self._ValidateParam(spec, "spec")
        if not isinstance(spec, dict):
            raise FP_ParameterError(
                "spec must be a MakeFeatStruc-shaped dict "
                "{feature_guid: value_guid | {...}}; got "
                f"{type(spec).__name__}"
            )
        if struct_guid is not None and not isinstance(struct_guid, str):
            raise FP_ParameterError(
                "struct_guid must be a GUID string or None; got "
                f"{type(struct_guid).__name__}"
            )

        allomorph = self._Resolve(allo_or_hvo, "MoForm")
        if getattr(allomorph, "ClassName", None) != "MoAffixAllomorph":
            raise FP_ParameterError(
                "SetRequiredFeatures requires a MoAffixAllomorph; got "
                f"{getattr(allomorph, 'ClassName', type(allomorph).__name__)}"
            )

        concrete_owner, prop_name = self._ResolveFeatureStrucOwner(allomorph)

        # Pure-read validation pass: every GUID must resolve BEFORE any
        # mutation, so a bad spec never leaves a partially-written struct.
        self.__ValidateRequiredFeaturesSpec(spec)

        c4_spec = feat_struc_spec_to_c4(spec)

        with self._TransactionCM("Set required features"):
            # Replace, don't merge: drop the existing struct (if any) so
            # the allomorph ends up with exactly `spec`. Clearing first
            # also guarantees `struct_guid` is honored -- _ApplyFeatureStruc
            # only uses it when it must CREATE the struct.
            setattr(concrete_owner, prop_name, None)
            self._ApplyFeatureStruc(
                concrete_owner,
                prop_name,
                c4_spec,
                struct_guid=struct_guid,
                on_unresolved="raise",
                label=f"Allomorph ({allomorph.ClassName}, {prop_name})",
            )

    # --- Navigation Operations ---

    @OperationsMethod
    def GetOwningEntry(self, allomorph_or_hvo):
        """
        Get the lexical entry that owns this allomorph.

        Args:
            allomorph_or_hvo: The IMoForm object (IMoStemAllomorph or
                IMoAffixAllomorph) or HVO.

        Returns:
            ILexEntry: The owning entry, or None if the allomorph has no
            owning entry anywhere above it in the ownership chain.

        Raises:
            FP_NullParameterError: If allomorph_or_hvo is None.

        Example:
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> owner = project.Allomorphs.GetOwningEntry(allomorphs[0])
            >>> print(project.LexEntry.GetHeadword(owner))
            run

            >>> # Round trip: GetAll walks entry -> allomorphs; this walks
            >>> # allomorph -> entry.
            >>> for allomorph in project.Allomorphs.GetAll():
            ...     owner = project.Allomorphs.GetOwningEntry(allomorph)
            ...     if owner is None:
            ...         continue
            ...     form = project.Allomorphs.GetForm(allomorph)
            ...     print(f"{form} -> {project.LexEntry.GetHeadword(owner)}")
            run -> run
            ran -> run

        Notes:
            - Returns None rather than raising when no owning entry exists.
              Callers must handle None; do not assume an entry is always
              found.
            - Climbs the ownership chain to the nearest ILexEntry ancestor
              (liblcm CmObject.cs:3349, OwnerOfClass walks Owner recursively
              and answers null when no ancestor of the class is found). It
              does NOT take a single `.Owner` hop: an IMoForm reached through
              an affix-form chain does not necessarily sit directly under its
              entry, so one hop can land on the wrong object. The one-hop
              `GetOwningEntry` implementations on EtymologyOperations,
              PronunciationOperations and VariantOperations are valid for
              their own owner shapes and are deliberately NOT the template
              here (D-A8).
            - The null guard runs BEFORE the ILexEntry cast, because casting
              a null result is the crash this guard exists to prevent.

        See Also:
            GetAll, GetForm, Create
        """
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")

        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")

        # Template: LexSenseOperations.GetOwningEntry (LexSenseOperations.py
        # :2826), not the one-hop `.Owner` siblings in this directory.
        # OwnerOfClass is confirmed present on IMoForm / IMoStemAllomorph /
        # IMoAffixAllomorph in tests/contract/snapshots/liblcm_baseline.json,
        # and returns null when there is no such ancestor
        # (liblcm src/SIL.LCModel/DomainImpl/CmObject.cs:3349).
        _owner = allomorph.OwnerOfClass(LexEntryTags.kClassId)
        if _owner is None:
            return None

        # Cast to the declared return type only after the null guard. Raw
        # OwnerOfClass output is typed ICmObject; pythonnet surfaces
        # ILexEntry members (LexemeFormOA, SensesOS, ...) only after the
        # explicit interface cast.
        return concrete(_owner)

    @OperationsMethod
    def GetStemName(self, allo_or_hvo):
        """
        Get the stem name object referenced by a stem allomorph.

        Reads ``IMoStemAllomorph.StemNameRA``. Unlike the ``Allomorph``
        wrapper's ``stem_name`` property -- which returns only the
        best-analysis Name *text* -- this returns the ``IMoStemName``
        object itself, so callers can distinguish "no stem name" (None)
        from "stem name with no Name text" (object whose Name is empty),
        and can read its other members (Abbreviation, RegionsOC).

        Args:
            allo_or_hvo: The allomorph object or HVO.

        Returns:
            IMoStemName | None: The referenced stem name object, or None
            when the allomorph is not a MoStemAllomorph or when no stem
            name is set. Never raises on the wrong ClassName (established
            read idiom in this file).

        Raises:
            FP_NullParameterError: If allo_or_hvo is None.

        Example:
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> stem_name = project.Allomorphs.GetStemName(allomorphs[0])
            >>> if stem_name is None:
            ...     print("no stem name set")
            ... else:
            ...     print(project.POS.GetStemNameText(stem_name))
            root

        Notes:
            - Affix allomorphs (MoAffixAllomorph) have no StemNameRA;
              they always yield None here, never an exception.
            - Pass the result to ``POSOperations.GetStemNameText`` /
              ``GetStemNameAbbreviation`` / ``GetStemNameRegionCount`` to
              read its multistrings and regions.

        See Also:
            SetStemName, GetOwningEntry
        """
        self._ValidateParam(allo_or_hvo, "allo_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")

        if getattr(allomorph, "ClassName", None) != "MoStemAllomorph":
            return None
        return getattr(allomorph, "StemNameRA", None)

    @OperationsMethod
    def SetStemName(self, allo_or_hvo, stem_name_or_hvo_or_None):
        """
        Set (or clear) the stem name referenced by a stem allomorph.

        Writes ``IMoStemAllomorph.StemNameRA``. The stem name must belong
        to the allomorph's own part of speech -- or to an ancestor POS in
        the POS hierarchy -- mirroring the ``pos_matches_or_is_descendant``
        check that callers previously had to hand-roll. Anything else is
        rejected rather than silently attached.

        Args:
            allo_or_hvo: The stem allomorph object or HVO.
            stem_name_or_hvo_or_None: The IMoStemName object or HVO to
                attach, or None to clear the reference.

        Returns:
            IMoStemAllomorph: The updated allomorph.

        Raises:
            FP_ReadOnlyError: If the project is not opened with write enabled.
            FP_NullParameterError: If allo_or_hvo is None.
            FP_ParameterError: If the allomorph is not a MoStemAllomorph;
                if the stem name is not an IMoStemName; if the stem name is
                not owned by the allomorph's own POS or an ancestor of it;
                or if the allomorph's POS cannot be determined.

        Example:
            >>> verb = project.POS.Find("Verb")
            >>> stem_names = project.POS.GetStemNames(verb)
            >>> entry = project.LexEntry.Find("run")
            >>> allomorphs = project.Allomorphs.GetAll(entry)
            >>> project.Allomorphs.SetStemName(allomorphs[0], stem_names[0])
            >>> # Clear it again
            >>> project.Allomorphs.SetStemName(allomorphs[0], None)

        Notes:
            - The allomorph's POS is found through its owning entry's stem
              MSA (``MoStemMsa.PartOfSpeechRA``); the stem name's POS is the
              nearest owning ``PartOfSpeech`` of the stem name object.
            - A stem name owned directly by the allomorph's POS, or by any
              ancestor POS (e.g. a "Verb" stem name used on a
              "Transitive Verb" subcategory allomorph), is accepted.
            - Clearing (None) needs no POS check.

        See Also:
            GetStemName, GetOwningEntry
        """
        self._EnsureWriteEnabled()

        self._ValidateParam(allo_or_hvo, "allo_or_hvo")

        allomorph = self._Resolve(allo_or_hvo, "MoForm")
        if getattr(allomorph, "ClassName", None) != "MoStemAllomorph":
            raise FP_ParameterError(
                "SetStemName requires a MoStemAllomorph; got "
                f"{getattr(allomorph, 'ClassName', type(allomorph).__name__)}"
            )

        stem_name = None
        if stem_name_or_hvo_or_None is not None:
            stem_name = self._Resolve(stem_name_or_hvo_or_None, "MoStemName")
            if getattr(stem_name, "ClassName", None) != "MoStemName":
                raise FP_ParameterError(
                    "stem_name_or_hvo_or_None must be an IMoStemName, its "
                    "HVO, or None; got "
                    f"{getattr(stem_name, 'ClassName', type(stem_name).__name__)}"
                )

            allo_pos = self.__GetAllomorphPos(allomorph)
            if allo_pos is None:
                raise FP_ParameterError(
                    "Cannot determine the part of speech of the allomorph's "
                    "owning entry (no stem MSA found); refusing to attach a "
                    "stem name"
                )
            sn_pos = self.__GetStemNamePos(stem_name)
            if sn_pos is None or not self.__PosMatchesOrIsAncestor(sn_pos, allo_pos):
                raise FP_ParameterError(
                    "Stem name is not owned by the allomorph's part of "
                    "speech or one of its ancestors; refusing to attach an "
                    "incompatible stem name"
                )

        with self._TransactionCM("Set stem name"):
            allomorph.StemNameRA = stem_name
        return allomorph

    # --- Private Helper Methods ---

    def __ValidateRequiredFeaturesSpec(self, spec, _path="spec"):
        """Recursively validate a ``SetRequiredFeatures`` spec WITHOUT mutating.

        Pure-read pass (validate-before-mutate, D5): the shape must be
        exactly what ``GetRequiredFeatures`` returns -- string GUID keys,
        GUID-string or nested-dict values -- and every feature/value GUID
        must resolve in this project via ``_ResolveFsByGuid``. Violations
        raise ``FP_ParameterError`` naming the offending path, before the
        caller touches the allomorph.
        """
        for feat_guid, value in spec.items():
            where = f"{_path}[{feat_guid!r}]"
            if not isinstance(feat_guid, str):
                raise FP_ParameterError(
                    "SetRequiredFeatures: feature key at "
                    f"{_path} must be a GUID string; got {feat_guid!r}"
                )
            if self._ResolveFsByGuid(feat_guid, kind="feature") is None:
                raise FP_ParameterError(
                    "SetRequiredFeatures: feature GUID "
                    f"{feat_guid!r} does not exist in this project"
                )
            if isinstance(value, dict):
                self.__ValidateRequiredFeaturesSpec(value, _path=where)
            elif not isinstance(value, str):
                raise FP_ParameterError(
                    "SetRequiredFeatures: value at "
                    f"{where} must be a GUID string or a nested dict; "
                    f"got {value!r}"
                )
            elif self._ResolveFsByGuid(value, kind="value") is None:
                raise FP_ParameterError(
                    "SetRequiredFeatures: value GUID "
                    f"{value!r} for feature {feat_guid!r} does not exist "
                    "in this project"
                )

    def __GetAllomorphPos(self, allomorph):
        """POS of the allomorph's owning entry, or None.

        Walks the ownership chain to the nearest ILexEntry, then reads
        the entry's stem MSA's ``PartOfSpeechRA`` (via
        ``get_pos_from_msa``). A stem entry can carry several MSAs, so
        the first pass prefers ``MoStemMsa`` and a second pass accepts
        any POS-bearing MSA before giving up with None.
        """
        owner = allomorph.OwnerOfClass(LexEntryTags.kClassId)
        if owner is None:
            return None
        entry = concrete(owner)

        msas = getattr(entry, "MorphoSyntaxAnalysesOC", None) or []
        for msa in msas:
            if getattr(msa, "ClassName", None) == "MoStemMsa":
                pos = get_pos_from_msa(msa)
                if pos is not None:
                    return pos
        for msa in msas:
            pos = get_pos_from_msa(msa)
            if pos is not None:
                return pos
        return None

    def __GetStemNamePos(self, stem_name):
        """Nearest owning IPartOfSpeech of a stem name, or None."""
        owner = stem_name.OwnerOfClass(PartOfSpeechTags.kClassId)
        if owner is None:
            return None
        return concrete(owner)

    @staticmethod
    def __PosMatchesOrIsAncestor(candidate_pos, pos):
        """True when ``candidate_pos`` is ``pos`` itself or an ancestor.

        Walks ``pos``'s ``Owner`` chain (subcategory POSs are owned by
        their parent POS) comparing HVOs. Mirrors the
        ``pos_matches_or_is_descendant`` check callers previously
        hand-rolled.
        """
        candidate_hvo = getattr(candidate_pos, "Hvo", None)
        if candidate_hvo is None:
            return False
        candidate_hvo = int(candidate_hvo)
        current = pos
        while current is not None:
            current_hvo = getattr(current, "Hvo", None)
            if current_hvo is not None and int(current_hvo) == candidate_hvo:
                return True
            current = getattr(current, "Owner", None)
        return False

    def __IsStemType(self, morph_type):
        """
        Determine if a morph type should use MoStemAllomorph or MoAffixAllomorph.

        Args:
            morph_type: IMoMorphType object, or a string morph-type name.

        Returns:
            bool: True if stem type (uses MoStemAllomorph), False if affix type

        Raises:
            FP_ParameterError: If morph_type is a string that does not
                resolve to a known morph type.

        Notes:
            Delegates to Shared.morph_type_utils.is_stem_morph_type -- the
            same classification used by LexEntryOperations.__IsStemType.
            Accepts a string here (in addition to an IMoMorphType object)
            so that callers passing a raw name never hit an AttributeError
            deep in this helper (see issue #213).
        """
        if isinstance(morph_type, str):
            resolved = find_morph_type(self.project, morph_type)
            if resolved is None:
                raise FP_ParameterError(morph_type_not_found_error(morph_type))
            morph_type = resolved

        return is_stem_morph_type(morph_type)

    # ------------------------------------------------------------------
    # Affix processes (MoAffixProcess): multi-part input, typed output
    # ------------------------------------------------------------------
    #
    # HCLoader reads an affix process in LoadAffixProcessAllomorph
    # (HCLoader.cs ~1383-1488; called from LoadAffixProcessAllomorphs
    # ~1143). Each InputOS element becomes one named pattern part
    # (1-based by position, 1386-1411): an IPhVariable is "any material"
    # (1389-1394); anything else goes through LoadPatternNode (2362-2440:
    # sequence, iteration, boundary, segment and natural-class contexts);
    # a part that cannot be loaded makes the whole allomorph invalid
    # (1407, logged by the caller at 1152-1154 and skipped). OutputOS is
    # read by class (1413-1470): MoInsertNC, MoCopyFromInput,
    # MoInsertPhones, MoModifyFromInput; a copy/modify names its input
    # part by ContentRA.IndexInOwner (1431, 1466). MorphTypeRA prefix or
    # suffix sets the reduplication hint (1472-1486).

    _WORD_BOUNDARY_NAME = "word boundary"

    @OperationsMethod
    def CreateAffixProcess(self, entry_or_hvo, input_parts, output_parts,
                           morphType=None):
        """
        Create a ``MoAffixProcess`` allomorph with a multi-part input and a
        list of output actions (reduplication, infixation, truncation...).

        Everything is validated before anything is written: an unresolvable
        phoneme, class or boundary marker, a word-boundary context, an
        alpha-variable constraint, a boundary marker or a phoneme in a
        ``PhNCSegments`` class with no code text (HermitCrab would reject
        them), an output naming an input part that does
        not exist, an empty ``InsertPhones``, or a ``ModifyInput`` whose
        class is not feature-based raises ``FP_ParameterError`` and leaves
        the entry untouched.

        Notes:
            The word boundary is refused because HermitCrab cannot load it as
            a context (HCLoader.cs 2397-2409): it fails at the top level or
            in an iteration, and inside a sequence the member is skipped, so
            the author's intent would be lost silently. The ``ModifyInput``
            refusal of a non-feature class is a semantic choice of this API
            (a modification is a set of feature values); HCLoader itself
            would accept any natural class there (1458-1465).

        Args:
            entry_or_hvo: The ILexEntry (or HVO) that will own the process.
            input_parts (list): Input parts; see
                ``flexicon.code.Shared.affix_process_spec``: ``Seg`` / ``NC``
                / ``Boundary`` (one context), a list of those (a sequence),
                ``AnyPart()``, or ``IterationPart(element, minimum, maximum)``.
            output_parts (list): Output actions: ``CopyInput(i)``,
                ``InsertPhones([...])``, ``InsertNC(nc)``,
                ``ModifyInput(i, feature_nc)``; ``i`` counts input parts
                from 0.
            morphType: An affix IMoMorphType or its name (``"prefix"``,
                ``"infix"``...), or None to inherit the entry's lexeme-form
                type. HermitCrab reads prefix/suffix as the reduplication
                hint (HCLoader.cs 1472-1486). A stem type is refused.

        Returns:
            IMoAffixProcess: the new allomorph (the lexeme form when the
            entry has none, else appended to the alternate forms).

        Raises:
            FP_ReadOnlyError: If the project is not write enabled.
            FP_ParameterError: On any invalid part (nothing is written).

        Example:
            >>> from flexicon import AnyPart, CopyInput, InsertPhones
            >>> a = project.Phonemes.Find("a")
            >>> ap = project.Allomorphs.CreateAffixProcess(
            ...     entry, [AnyPart()],
            ...     [CopyInput(0), InsertPhones([a]), CopyInput(0)],
            ...     morphType="prefix")

        Notes:
            - Sequence and iteration members are owned by
              ``PhonologicalDataOA.ContextsOS`` (as for phonological rule
              contexts); Delete / SetAffixProcess / RemoveAffixProcessPart
              remove them with their process.
            - LCM gives a new MoAffixProcess a default input (one variable)
              and output (a copy of it); both are replaced by the arguments.
            - Not read by HCLoader and not written here: the entry's MSA,
              environments, inflection classes (see the other Allomorphs
              and MSA methods).
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(entry_or_hvo, "entry_or_hvo")
        entry = self._Resolve(entry_or_hvo, "LexEntry")
        morph_type = self.__AffixProcessMorphType(entry, morphType)
        plan = self.__PlanAffixProcess(input_parts, output_parts)
        services = self.__AffixProcessServices()

        with self._TransactionCM("Create affix process"):
            process = services["process"].Create()
            # Ownership first: properties are written only once owned.
            if not entry.LexemeFormOA:
                entry.LexemeFormOA = process
            else:
                entry.AlternateFormsOS.Add(process)
            process.MorphTypeRA = morph_type
            self.__BuildAffixProcess(process, plan, services)
            return process

    @OperationsMethod
    def GetAffixProcess(self, allomorph_or_hvo):
        """
        Read an affix process back as spec objects.

        Returns:
            dict: ``{"input": [...], "output": [...]}`` using the same spec
            types as ``CreateAffixProcess`` (``Seg``/``NC``/``Boundary``,
            lists for sequences, ``AnyPart``, ``IterationPart``; ``CopyInput``,
            ``InsertPhones``, ``InsertNC``, ``ModifyInput``). A part whose
            context is unset reads back with ``None`` in it, as HCLoader
            would skip or reject it.

        Raises:
            FP_ParameterError: If the allomorph is not a MoAffixProcess.
        """
        process = self.__RequireAffixProcess(allomorph_or_hvo, "GetAffixProcess")
        inputs = list(process.InputOS)
        input_hvos = [int(p.Hvo) for p in inputs]
        return {
            "input": [self.__ReadInputPart(p) for p in inputs],
            "output": [self.__ReadOutputPart(m, input_hvos)
                       for m in process.OutputOS],
        }

    @OperationsMethod
    def SetAffixProcess(self, allomorph_or_hvo, input_parts=None,
                        output_parts=None):
        """
        Replace an affix process's input and/or output.

        ``None`` leaves that side unchanged. Replacing only the input
        rebuilds the existing output actions against the new input parts
        (same actions, same order; CopyInput/ModifyInput point at the new
        parts by index). Output actions are validated against the input that
        will exist afterwards, so replacing only the input is refused if a
        kept action names a part that would be gone. All validation and
        reading of kept outputs precede the first write; the write is
        all-or-nothing.

        Raises:
            FP_ReadOnlyError: If the project is not write enabled.
            FP_ParameterError: On any invalid part or a non-MoAffixProcess.
        """
        self._EnsureWriteEnabled()
        process = self.__RequireAffixProcess(allomorph_or_hvo, "SetAffixProcess")
        if input_parts is None and output_parts is None:
            return process
        services = self.__AffixProcessServices()

        if input_parts is None:
            input_hvos = [int(p.Hvo) for p in process.InputOS]
            plan_in = None
            n_input = len(input_hvos)
        else:
            plan_in = self.__PlanInputParts(input_parts)
            n_input = len(plan_in)
        if output_parts is None:
            kept = [self.__ReadOutputPart(m, [int(p.Hvo) for p in process.InputOS])
                    for m in process.OutputOS]
            self.__CheckKeptOutputs(kept, n_input)
            # Keep the outputs: re-plan the read-back specs against the new
            # input (before any write), rebuild them after the replacement.
            plan_out = self.__PlanOutputParts(kept, n_input) \
                if plan_in is not None else None
        else:
            plan_out = self.__PlanOutputParts(output_parts, n_input)

        with self._TransactionCM("Set affix process"):
            if plan_in is not None:
                # Outputs hold references into the input: clear them first
                # (they are rebuilt below from the new or the kept specs).
                pool_members = self.__AffixProcessPoolMembers(process)
                self.__ClearOwningSequence(process.OutputOS)
                self.__ClearOwningSequence(process.InputOS)
                self.__RemovePoolMembers(pool_members)
                self.__BuildInputParts(process, plan_in, services)
            if plan_out is not None:
                self.__ClearOwningSequence(process.OutputOS)
                self.__BuildOutputParts(process, plan_out, services)
        return process

    @OperationsMethod
    def MoveAffixProcessPart(self, allomorph_or_hvo, side, from_index, to_index):
        """
        Reorder one input or output part of an affix process.

        Args:
            allomorph_or_hvo: The MoAffixProcess.
            side (str): ``"input"`` or ``"output"``.
            from_index (int): Current position (0-based).
            to_index (int): New position.

        Notes:
            Output actions refer to input parts by object, so moving an input
            part keeps every CopyInput/ModifyInput pointing at the same
            part; HermitCrab numbers parts by position (HCLoader.cs 1431),
            which follows the move.

        Raises:
            FP_ParameterError: Bad side, or an index out of range.
        """
        self._EnsureWriteEnabled()
        process = self.__RequireAffixProcess(allomorph_or_hvo, "MoveAffixProcessPart")
        seq = self.__SideSequence(process, side)
        self.__CheckPartIndex(seq, from_index, side, "from_index")
        self.__CheckPartIndex(seq, to_index, side, "to_index")
        if from_index == to_index:
            return
        with self._TransactionCM(f"Move affix process {side} part"):
            self._Members(process, "InputOS" if side == "input" else "OutputOS") \
                .move_to(seq[from_index], to_index)

    @OperationsMethod
    def RemoveAffixProcessPart(self, allomorph_or_hvo, side, index):
        """
        Delete one input or output part of an affix process.

        Removing an input part that an output action still names is refused
        (remove or change the action first); the allomorph is never left
        pointing at a part that is gone.

        Raises:
            FP_ParameterError: Bad side/index, or the input part is in use.
        """
        self._EnsureWriteEnabled()
        process = self.__RequireAffixProcess(allomorph_or_hvo, "RemoveAffixProcessPart")
        seq = self.__SideSequence(process, side)
        self.__CheckPartIndex(seq, index, side, "index")
        part = seq[index]
        pool_members = []
        if side == "input":
            part_hvo = int(part.Hvo)
            for mapping in process.OutputOS:
                target = self.__MappingInputTarget(mapping)
                if target is not None and int(target.Hvo) == part_hvo:
                    raise FP_ParameterError(
                        f"Input part {index} is used by an output action "
                        f"({mapping.ClassName}); remove or change that action first."
                    )
            pool_members = self.__AffixProcessPoolMembers(process, only=part)
        with self._TransactionCM(f"Remove affix process {side} part"):
            self._Members(process, "InputOS" if side == "input" else "OutputOS") \
                .remove(part)
            self.__RemovePoolMembers(pool_members)

    @OperationsMethod
    def MoveAlternate(self, allomorph_or_hvo, new_index):
        """
        Move an alternate-form allomorph (e.g. an affix process) to
        ``new_index`` in its entry's ``AlternateFormsOS``.

        Raises:
            FP_ParameterError: If the allomorph is the lexeme form or not
                an alternate form, or ``new_index`` is out of range.
        """
        self._EnsureWriteEnabled()
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        owner = self._GetTypedOwner(allomorph)
        if owner is None or getattr(owner, "AlternateFormsOS", None) is None:
            raise FP_ParameterError("Allomorph has no owning entry")
        members = self._Members(owner, "AlternateFormsOS")
        members.require(allomorph)
        count = owner.AlternateFormsOS.Count
        if not isinstance(new_index, int) or not 0 <= new_index < count:
            raise FP_ParameterError(
                f"new_index {new_index!r} is out of range for AlternateFormsOS "
                f"of length {count}")
        with self._TransactionCM("Move alternate allomorph"):
            members.move_to(allomorph, new_index)

    # -- affix process: validation (no writes) ---------------------------

    def __AffixProcessMorphType(self, entry, morph_type):
        if isinstance(morph_type, str):
            resolved = find_morph_type(self.project, morph_type)
            if resolved is None:
                raise FP_ParameterError(morph_type_not_found_error(morph_type))
            morph_type = resolved
        if morph_type is None:
            lexeme = entry.LexemeFormOA
            if not lexeme or not lexeme.MorphTypeRA:
                raise FP_ParameterError(
                    "Cannot inherit morph type: entry has no LexemeFormOA with "
                    "MorphTypeRA. Provide morphType (an affix type such as "
                    "'prefix', 'suffix' or 'infix').")
            morph_type = lexeme.MorphTypeRA
        if is_stem_morph_type(morph_type):
            raise FP_ParameterError(
                "An affix process needs an affix morph type (prefix, suffix, "
                "infix, circumfix...); got a stem type.")
        return morph_type

    def __AffixProcessServices(self):
        locator = self.project.project.ServiceLocator
        wanted = {
            "process": IMoAffixProcessFactory,
            "copy": IMoCopyFromInputFactory,
            "phones": IMoInsertPhonesFactory,
            "nc": IMoInsertNCFactory,
            "modify": IMoModifyFromInputFactory,
            "variable": IPhVariableFactory,
            "iteration": IPhIterationContextFactory,
            "sequence": IPhSequenceContextFactory,
            "seg": IPhSimpleContextSegFactory,
            "ncctx": IPhSimpleContextNCFactory,
            "bdry": IPhSimpleContextBdryFactory,
        }
        services = {}
        for key, iface in wanted.items():
            service = locator.GetService(iface)
            if service is None:
                raise FP_ParameterError(f"{iface.__name__} service is unavailable.")
            services[key] = service
        return services

    def __PlanAffixProcess(self, input_parts, output_parts):
        plan_in = self.__PlanInputParts(input_parts)
        plan_out = self.__PlanOutputParts(output_parts, len(plan_in))
        return plan_in, plan_out

    def __PlanInputParts(self, input_parts):
        if input_parts is None or isinstance(input_parts, (str, bytes)):
            raise FP_ParameterError("input_parts must be a list of parts.")
        parts = list(input_parts)
        if not parts:
            raise FP_ParameterError(
                "input_parts is empty: an affix process needs at least one "
                "input part (use [AnyPart()] for a null input).")
        plan = []
        for i, part in enumerate(parts):
            slot = f"input_parts[{i}]"
            if isinstance(part, AnyPart):
                plan.append(("var",))
            elif isinstance(part, IterationPart):
                if not isinstance(part.minimum, int) or not isinstance(part.maximum, int) \
                        or part.minimum < 0 or part.maximum < -1 \
                        or (part.maximum != -1 and part.maximum < part.minimum):
                    raise FP_ParameterError(
                        f"{slot}: IterationPart minimum must be >= 0 and maximum -1 or "
                        f">= minimum (got {part.minimum!r}, {part.maximum!r}).")
                plan.append(("iter", part.minimum, part.maximum,
                             self.__PlanContext(part.element, slot + ".element")))
            elif isinstance(part, (list, tuple)):
                if not part:
                    raise FP_ParameterError(f"{slot}: a sequence cannot be empty.")
                members = [self.__PlanContext(e, f"{slot}[{j}]")
                           for j, e in enumerate(part)]
                plan.append(("ctx", members[0]) if len(members) == 1
                            else ("seq", members))
            else:
                plan.append(("ctx", self.__PlanContext(part, slot)))
        if any(p[0] in ("seq", "iter") for p in plan) \
                and self.project.lp.PhonologicalDataOA is None:
            raise FP_ParameterError(
                "Project has no phonological data; cannot own sequence or "
                "iteration members.")
        return plan

    def __PlanContext(self, elem, slot):
        """Resolve one Seg/NC/Boundary to ``(kind, object)``."""
        if isinstance(elem, Seg):
            if isinstance(elem.phoneme, (list, tuple)):
                raise FP_ParameterError(f"{slot}: Seg.phoneme must be a single phoneme.")
            phoneme = self._Resolve(elem.phoneme, "PhPhoneme")
            self.__RequireClass(phoneme, ("PhPhoneme",), slot)
            self.__RequireCodeText(phoneme, slot)
            return ("seg", phoneme)
        if isinstance(elem, NC):
            if elem.plus or elem.minus:
                raise FP_ParameterError(
                    f"{slot}: alpha-variable constraints (plus/minus) are not "
                    "supported in an affix process input: HCLoader loads these "
                    "contexts without a variable table (HCLoader.cs 1399, "
                    "2794-2822) and would fail.")
            nc = self._Resolve(elem.natural_class, "PhNaturalClass")
            self.__RequireClass(nc, ("PhNCSegments", "PhNCFeatures"), slot)
            if nc.ClassName == "PhNCSegments":
                # HCLoader rejects the class if a member has no code text
                # (TryLoadNaturalClass, HCLoader.cs 2845-2855).
                for k, seg in enumerate(concrete(nc).SegmentsRC):
                    self.__RequireCodeText(seg, f"{slot} (segment {k})")
            return ("nc", nc)
        if isinstance(elem, Boundary):
            marker = self.__FindAffixBoundary(elem.marker, slot)
            # No code text: absent from HCLoader's character table, so the
            # input part is unloadable (HCLoader.cs 2747-2757, 1407).
            self.__RequireCodeText(marker, slot)
            return ("bdry", marker)
        raise FP_ParameterError(
            f"{slot}: expected Seg, NC or Boundary, got {type(elem).__name__}.")

    def __PlanOutputParts(self, output_parts, n_input):
        if output_parts is None or isinstance(output_parts, (str, bytes)):
            raise FP_ParameterError("output_parts must be a list of actions.")
        plan = []
        for i, act in enumerate(list(output_parts)):
            slot = f"output_parts[{i}]"
            if isinstance(act, CopyInput):
                plan.append(("copy", self.__CheckInputIndex(act.index, n_input, slot)))
            elif isinstance(act, ModifyInput):
                idx = self.__CheckInputIndex(act.index, n_input, slot)
                nc = self._Resolve(act.natural_class, "PhNaturalClass")
                # A semantic choice: HCLoader would accept any natural class
                # here (HCLoader.cs 1458-1465); a modification is a set of
                # feature values, which only PhNCFeatures carries.
                self.__RequireClass(
                    nc, ("PhNCFeatures",), slot + ".natural_class",
                    "ModifyInput needs a feature-based natural class "
                    "(NaturalClasses.CreateFeatureBased)")
                plan.append(("modify", idx, nc))
            elif isinstance(act, InsertNC):
                nc = self._Resolve(act.natural_class, "PhNaturalClass")
                self.__RequireClass(nc, ("PhNCSegments", "PhNCFeatures"), slot)
                plan.append(("nc", nc))
            elif isinstance(act, InsertPhones):
                items = list(act.items)
                if not items:
                    raise FP_ParameterError(f"{slot}: InsertPhones has no items.")
                units = []
                for j, item in enumerate(items):
                    islot = f"{slot}.items[{j}]"
                    if isinstance(item, Boundary):
                        marker = self.__FindAffixBoundary(item.marker, islot)
                        self.__RequireCodeText(marker, islot)
                        units.append(marker)
                    else:
                        phoneme = self._Resolve(item, "PhPhoneme")
                        self.__RequireClass(phoneme, ("PhPhoneme",), islot)
                        self.__RequireCodeText(phoneme, islot)
                        units.append(phoneme)
                plan.append(("phones", units))
            else:
                raise FP_ParameterError(
                    f"{slot}: expected CopyInput, InsertPhones, InsertNC or "
                    f"ModifyInput, got {type(act).__name__}.")
        return plan

    def __CheckKeptOutputs(self, kept, n_input):
        for i, act in enumerate(kept):
            idx = getattr(act, "index", None)
            if isinstance(act, (CopyInput, ModifyInput)) and (
                    idx is None or not 0 <= idx < n_input):
                raise FP_ParameterError(
                    f"The kept output action {i} names input part {idx!r}, "
                    f"which would not exist with {n_input} input parts; pass "
                    "output_parts as well.")

    def __CheckInputIndex(self, index, n_input, slot):
        if isinstance(index, bool) or not isinstance(index, int) \
                or not 0 <= index < n_input:
            raise FP_ParameterError(
                f"{slot}: input part index {index!r} is out of range "
                f"(there are {n_input} input parts, numbered from 0).")
        return index

    def __RequireClass(self, obj, class_names, slot, hint=None):
        name = getattr(obj, "ClassName", None)
        if name not in class_names:
            raise FP_ParameterError(
                f"{slot}: expected {' or '.join(class_names)}, got {name!r}."
                + (f" {hint}." if hint else ""))

    @staticmethod
    def __TsText(value):
        text = getattr(value, "Text", value)
        return str(text).replace("◌", "").strip() if text else ""

    def __CodeText(self, unit):
        """Text HCLoader reads for a terminal unit (HCLoader.cs 1440-1451)."""
        codes = unit.CodesOS
        if codes.Count == 0:
            return ""
        rep = codes[0].Representation
        if unit.ClassName == "PhBdryMarker":
            return self.__TsText(rep.BestVernacularAlternative)
        return self.__TsText(rep.VernacularDefaultWritingSystem)

    def __RequireCodeText(self, unit, slot):
        if not self.__CodeText(unit):
            raise FP_ParameterError(
                f"{slot}: it has no code text in the default vernacular "
                "writing system, so HermitCrab cannot load it "
                "(HCLoader.cs 1440-1451).")

    def __FindAffixBoundary(self, marker_name, slot):
        phon = self.project.lp.PhonologicalDataOA
        if phon is None or phon.PhonemeSetsOS.Count == 0:
            raise FP_ParameterError(f"{slot}: project has no phoneme set / boundary markers.")
        markers = list(phon.PhonemeSetsOS[0].BoundaryMarkersOC)
        found = None
        for m in markers:
            names = {self.__TsText(m.Name.BestAnalysisAlternative)}
            if m.CodesOS.Count:
                names.add(self.__CodeText(m))
            if marker_name in names:
                found = m
                break
        if found is None:
            raise FP_ParameterError(
                f"{slot}: boundary marker {marker_name!r} not found in the "
                "project's boundary markers.")
        if found.Guid == LangProjectTags.kguidPhRuleWordBdry:
            raise FP_ParameterError(
                f"{slot}: the word boundary cannot be used in an affix "
                "process: HCLoader cannot load it as a context (HCLoader.cs "
                "2397-2409), so it fails at the top level or in an iteration, "
                "and is silently dropped inside a sequence (a failed member "
                "is skipped, 2377-2379), losing what was authored.")
        return found

    def __RequireAffixProcess(self, allomorph_or_hvo, method_name):
        self._ValidateParam(allomorph_or_hvo, "allomorph_or_hvo")
        allomorph = self._Resolve(allomorph_or_hvo, "MoForm")
        if getattr(allomorph, "ClassName", None) != "MoAffixProcess":
            raise FP_ParameterError(
                f"{method_name} requires a MoAffixProcess; got "
                f"{getattr(allomorph, 'ClassName', type(allomorph).__name__)}.")
        return concrete(allomorph)

    def __SideSequence(self, process, side):
        if side == "input":
            return process.InputOS
        if side == "output":
            return process.OutputOS
        raise FP_ParameterError(f"side must be 'input' or 'output', got {side!r}.")

    def __CheckPartIndex(self, seq, index, side, name):
        if isinstance(index, bool) or not isinstance(index, int) \
                or not 0 <= index < seq.Count:
            raise FP_ParameterError(
                f"{name} {index!r} is out of range for the {side} "
                f"({seq.Count} parts).")

    # -- affix process: writes (inside the caller's bracket) --------------

    def __BuildAffixProcess(self, process, plan, services):
        plan_in, plan_out = plan
        # LCM seeds a new MoAffixProcess with one PhVariable input and a
        # MoCopyFromInput of it (observed live); replace that default with
        # exactly what was asked for.
        self.__ClearOwningSequence(process.OutputOS)
        self.__ClearOwningSequence(process.InputOS)
        self.__BuildInputParts(process, plan_in, services)
        self.__BuildOutputParts(process, plan_out, services)

    def __NewContext(self, kind, obj, services, owner_add):
        """Create a simple context, own it via ``owner_add``, then populate."""
        with self._TransactionCM("Create affix process context"):
            ctx = services[{"seg": "seg", "nc": "ncctx", "bdry": "bdry"}[kind]].Create()
            owner_add(ctx)                  # ownership before population
            ctx.FeatureStructureRA = obj
            return ctx

    def __BuildInputParts(self, process, plan_in, services):
        with self._TransactionCM("Build affix process input"):
            phon = self.project.lp.PhonologicalDataOA
            for part in plan_in:
                tag = part[0]
                if tag == "var":
                    process.InputOS.Add(services["variable"].Create())
                elif tag == "ctx":
                    kind, obj = part[1]
                    self.__NewContext(kind, obj, services, process.InputOS.Add)
                elif tag == "seq":
                    seq = services["sequence"].Create()
                    process.InputOS.Add(seq)    # MembersRS needs an owned sequence
                    seq = concrete(seq)
                    for kind, obj in part[1]:
                        member = self.__NewContext(kind, obj, services, phon.ContextsOS.Add)
                        seq.MembersRS.Add(member)
                else:                           # iter
                    _, minimum, maximum, (kind, obj) = part
                    it = services["iteration"].Create()
                    process.InputOS.Add(it)
                    it = concrete(it)
                    it.Minimum = minimum
                    it.Maximum = maximum
                    it.MemberRA = self.__NewContext(kind, obj, services, phon.ContextsOS.Add)

    def __BuildOutputParts(self, process, plan_out, services):
        with self._TransactionCM("Build affix process output"):
            for part in plan_out:
                tag = part[0]
                if tag == "copy":
                    m = services["copy"].Create()
                    process.OutputOS.Add(m)
                    concrete(m).ContentRA = process.InputOS[part[1]]
                elif tag == "modify":
                    m = services["modify"].Create()
                    process.OutputOS.Add(m)
                    m = concrete(m)
                    m.ContentRA = process.InputOS[part[1]]
                    m.ModificationRA = part[2]
                elif tag == "nc":
                    m = services["nc"].Create()
                    process.OutputOS.Add(m)
                    concrete(m).ContentRA = part[1]
                else:                           # phones
                    m = services["phones"].Create()
                    process.OutputOS.Add(m)
                    m = concrete(m)
                    for unit in part[1]:
                        m.ContentRS.Add(unit)

    def __ClearOwningSequence(self, seq):
        with self._TransactionCM("Clear affix process sequence"):
            while seq.Count > 0:
                seq.RemoveAt(seq.Count - 1)

    def __AffixProcessPoolMembers(self, process, only=None):
        """Contexts parked in ContextsOS for the process's input (snapshot)."""
        found = []
        parts = [only] if only is not None else list(process.InputOS)
        for part in parts:
            name = getattr(part, "ClassName", None)
            if name == "PhSequenceContext":
                found.extend(list(concrete(part).MembersRS))
            elif name == "PhIterationContext":
                member = concrete(part).MemberRA
                if member is not None:
                    found.append(member)
        return found

    def __RemovePoolMembers(self, members):
        if not members:
            return
        phon = self.project.lp.PhonologicalDataOA
        if phon is None:
            return
        pool = self._Members(phon, "ContextsOS")
        with self._TransactionCM("Remove affix process pool members"):
            for member in members:
                if member is not None and pool.contains(member):
                    pool.remove(member)

    # -- affix process: read back -----------------------------------------

    def __ReadContext(self, ctx):
        name = getattr(ctx, "ClassName", None)
        ctx = concrete(ctx)
        if name == "PhSimpleContextSeg":
            return Seg(ctx.FeatureStructureRA)
        if name == "PhSimpleContextNC":
            return NC(ctx.FeatureStructureRA, tuple(ctx.PlusConstrRS),
                      tuple(ctx.MinusConstrRS))
        if name == "PhSimpleContextBdry":
            return Boundary(self.__BoundaryName(ctx.FeatureStructureRA))
        return None

    def __BoundaryName(self, marker):
        if marker is None:
            return None
        return self.__TsText(marker.Name.BestAnalysisAlternative) \
            or self.__CodeText(marker)

    def __ReadInputPart(self, part):
        name = getattr(part, "ClassName", None)
        if name == "PhVariable":
            return AnyPart()
        if name == "PhSequenceContext":
            return [self.__ReadContext(m) for m in concrete(part).MembersRS]
        if name == "PhIterationContext":
            it = concrete(part)
            member = it.MemberRA
            return IterationPart(self.__ReadContext(member) if member is not None else None,
                        int(it.Minimum), int(it.Maximum))
        return self.__ReadContext(part)

    def __MappingInputTarget(self, mapping):
        if getattr(mapping, "ClassName", None) in ("MoCopyFromInput", "MoModifyFromInput"):
            return concrete(mapping).ContentRA
        return None

    def __ReadOutputPart(self, mapping, input_hvos):
        name = getattr(mapping, "ClassName", None)
        m = concrete(mapping)

        def index_of(target):
            if target is None:
                return None
            hvo = int(target.Hvo)
            return input_hvos.index(hvo) if hvo in input_hvos else None

        if name == "MoCopyFromInput":
            return CopyInput(index_of(m.ContentRA))
        if name == "MoModifyFromInput":
            return ModifyInput(index_of(m.ContentRA), m.ModificationRA)
        if name == "MoInsertNC":
            return InsertNC(m.ContentRA)
        if name == "MoInsertPhones":
            items = []
            for unit in m.ContentRS:
                if unit.ClassName == "PhBdryMarker":
                    items.append(Boundary(self.__BoundaryName(unit)))
                else:
                    items.append(unit)
            return InsertPhones(tuple(items))
        raise FP_ParameterError(f"Unexpected output mapping class {name!r}.")

    def __WSHandle(self, wsHandle):
        """
        Get writing system handle, defaulting to vernacular WS for allomorph forms.

        Args:
            wsHandle: Optional writing system handle.

        Returns:
            int: The writing system handle.
        """
        if wsHandle is None:
            return self.project.project.DefaultVernWs
        return self.project._FLExProject__WSHandle(wsHandle, self.project.project.DefaultVernWs)
