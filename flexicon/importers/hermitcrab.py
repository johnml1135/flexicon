#
#   hermitcrab.py
#
#   Module: hermitcrab
#           ImportHermitCrabGrammar: builds a new FieldWorks project from a
#           HermitCrabInput grammar.xml through flexicon's own API (no raw
#           LCM). This is the authoring logic for building fieldworks-parser-
#           conformance witnesses with flexicon.
#
#           Command line: python -m flexicon.importers.hermitcrab
#                         <grammar.xml> <projects-dir> [--name NAME]
#           Exit 0 imported, 1 usage, 7 refused (named construct, nothing
#           written), 2 import failed (project removed).
#
#   Platform: Python.NET
#             FieldWorks Version 9+
#
#   Copyright 2026
#

"""
Import a HermitCrab ``grammar.xml`` into a new FieldWorks project.

The grammar is parsed and validated first (``hermitcrab_parse``); every
unsupported construct is a ``HermitCrabImportRefusal`` naming its element path,
raised before the project exists. The import is all or nothing: if writing
fails part-way the half-made project folder is deleted.

Example::

    from flexicon.importers.hermitcrab import ImportHermitCrabGrammar
    report = ImportHermitCrabGrammar("grammar.xml", "/tmp/Projects", "MyGrammar")
    print(report["counts"])
"""

import logging
import os
import shutil
import sys

from .hermitcrab_parse import (ADJACENCY, HermitCrabImportRefusal, affix_form,
                               env_abbreviation, parse_grammar)

logger = logging.getLogger(__name__)

# Exit codes of the command line, as xample-projector's `author`.
EXIT_OK, EXIT_USAGE, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2, 7


def _env_text(env, nc_abbrev, seg_rep):
    """FieldWorks environment text ("/ [C] _ #") for a parsed environment."""
    def term(t):
        text = "[%s]" % nc_abbrev[t.nc] if t.nc is not None else seg_rep[t.seg]
        return "(%s)" % text if t.optional else text

    def side(terms, anchored, left):
        toks = [term(t) for t in terms]
        if not anchored:
            return " ".join(toks)
        if not toks:
            return "#"
        if left:
            toks[0] = "#" + toks[0]
        else:
            toks[-1] = toks[-1] + "#"
        return " ".join(toks)

    left = side(env.left, env.left_anchored, True)
    right = side(env.right, env.right_anchored, False)
    text = "/ "
    if left:
        text += left + " "
    text += "_"
    if right:
        text += " " + right
    return text


class _Importer:
    def __init__(self, project, model):
        # Lazy, like _runtime(): importing this module must not load the .NET runtime.
        from flexicon import (AnyPart, Boundary, CopyInput, InsertNC, InsertPhones,
                              IterationPart, ModifyInput, NC, Seg)
        self.Boundary, self.NC, self.Seg = Boundary, NC, Seg
        self.AnyPart, self.IterationPart = AnyPart, IterationPart
        self.CopyInput, self.InsertPhones = CopyInput, InsertPhones
        self.InsertNC, self.ModifyInput = InsertNC, ModifyInput
        self.p = project
        self.m = model
        self.guids = {}
        self.counts = {}
        self.pos = {}
        self.feat = {}
        self.sym = {}
        self.seg = {}
        self.nc = {}
        self.mpr = {}
        self.hfeat = {}      # head feature id -> IFsFeatDefn (MsFeatureSystemOA)
        self.hsym = {}       # head symbol id -> IFsSymFeatVal
        self.stem_name = {}  # stem name id -> IMoStemName
        self.msa = {}        # morpheme id (entry / rule) -> MSA
        self.allo = {}       # allomorph / subrule id -> IMoForm
        self.slots = {}      # rule id -> [slot objects]
        self.nc_abbrev = {c.id: env_abbreviation(c.name)
                          for c in list(model.seg_classes) + list(model.feat_classes)}
        self.seg_rep = {s.id: s.representations[0] for s in model.phonemes}

    def note(self, ident, obj, kind):
        if ident is not None:
            self.guids[ident] = str(obj.Guid)
        self.counts[kind] = self.counts.get(kind, 0) + 1

    # ---------------------------------------------------------- phonology
    def build_pos_and_features(self):
        for ident, name in self.m.pos:
            self.pos[ident] = self.p.POS.Create(name, name)
            self.note(ident, self.pos[ident], "PartOfSpeech")
        for f in self.m.features:
            feat = self.p.PhonFeatures.Create(f.name, f.name)
            self.feat[f.id] = feat
            self.note(f.id, feat, "FsClosedFeature")
            for sid, text in f.symbols:
                val = self.p.PhonFeatures.CreateValue(feat, text, text)
                self.sym[sid] = val
                self.note(sid, val, "FsSymFeatVal")
        # Each MPR feature is the FieldWorks object HCLoader derives it from, by its group:
        # an exception feature (ProdRestrict), an inflection class, or an inflectional
        # variant type (HCLoader.cs 181-205).
        self.build_infl_types()
        for ident, text in self.m.mpr:
            kind = self.m.mpr_kind[ident]
            if kind == "exception":
                feat = self.p.InflectionFeatures.ExceptionFeatureCreate(text)
                self.note(ident, feat, "ProdRestrict")
            elif kind == "class":
                feat = self.p.InflectionFeatures.InflectionClassCreate(
                    text, pos=self.pos[self.m.class_pos[ident]])
                self.p.InflectionFeatures.InflectionClassSetAbbreviation(feat, text)
                self.note(ident, feat, "MoInflClass")
            else:
                feat = self.infl_type[text]
                self.note(ident, feat, "LexEntryInflType")
            self.mpr[ident] = feat

    def build_infl_types(self):
        """The variant types HCLoader turns into the ``lexEntryInflTypes`` group (cs 201-205).
        Every FieldWorks project starts with three (Irregular, Past, Plural), so a grammar that
        has no such group keeps them (a witness holds them too); one that has the group gets
        exactly its types: a default of the same name is reused, any other is deleted, and a
        missing one is created."""
        self.infl_type = {}
        wanted = [t for i, t in self.m.mpr if self.m.mpr_kind[i] == "infltype"]
        if not wanted:
            return
        V = self.p.Variants
        have = {}
        for t in list(V.GetAllTypes()):
            if getattr(t, "ClassName", None) == "LexEntryInflType":
                have[V.GetTypeName(t)] = t
        for name, t in have.items():
            if name not in wanted:
                V.DeleteType(t)
        for name in wanted:
            self.infl_type[name] = have.get(name) or V.CreateInflType(name)

    # --------------------------------------------------- head features, stem names
    def build_head_features(self):
        """The syntactic feature system: HCLoader loads every feature of
        MsFeatureSystemOA (cs 2699-2713), named by its abbreviation."""
        feats = self.p.InflectionFeatures
        for f in self.m.head_features:
            if f.complex:
                feat = feats.Create(f.name, f.name, type="complex")
                self.note(f.id, feat, "FsComplexFeature")
            else:
                feat = feats.Create(f.name, f.name)
                self.note(f.id, feat, "FsClosedFeature(head)")
                for sid, text in f.symbols:
                    val = feats.CreateValue(feat, text, text)
                    self.hsym[sid] = val
                    self.note(sid, val, "FsSymFeatVal(head)")
            self.hfeat[f.id] = feat

    def head_spec(self, fs):
        """A parsed head feature structure as the ``{feature guid: value guid | nested}``
        spec the MSA, allomorph and stem name setters take."""
        return {str(self.hfeat[fid].Guid):
                (str(self.hsym[v].Guid) if isinstance(v, str) else self.head_spec(v))
                for fid, v in fs}

    def build_stem_names(self):
        for sn in self.m.stem_names:
            obj = self.p.POS.CreateStemName(
                self.pos[sn.pos_id], sn.name, sn.name,
                regions=[self.head_spec(r) for r in sn.regions])
            self.stem_name[sn.id] = obj
            self.note(sn.id, obj, "MoStemName")

    def build_phonemes(self):
        self.p.Phonemes.EnsurePhonemeSet()
        self.p.Phonemes.EnsureBoundaryMarkers()
        for ph in self.m.phonemes:
            obj = self.p.Phonemes.Create(ph.representations[0])
            for extra in ph.representations[1:]:
                self.p.Phonemes.AddCode(obj, extra)
            if ph.values:
                self.p.PhonFeatures.MakeFeatStruc(
                    [(self.feat[f], self.sym[s]) for f, s in ph.values], owner=obj)
            self.seg[ph.id] = obj
            self.note(ph.id, obj, "PhPhoneme")
        # The well-known markers ("+", "#") are seeded by EnsureBoundaryMarkers; check
        # each declared one exists in the project rather than count it on trust.
        have = {self.p.Phonemes.GetBoundaryMarkerRepresentation(b)
                for b in self.p.Phonemes.GetBoundaryMarkers()}
        for ident, rep in self.m.boundaries:
            if rep not in have:
                raise RuntimeError("boundary marker %r is not in the new project" % rep)
            self.counts["PhBdryMarker"] = self.counts.get("PhBdryMarker", 0) + 1
        for c in self.m.seg_classes:
            nc = self.p.NaturalClasses.Create(c.name, env_abbreviation(c.name))
            for sid in c.segment_ids:
                self.p.NaturalClasses.AddPhoneme(nc, self.seg[sid])
            self.nc[c.id] = nc
            self.note(c.id, nc, "PhNCSegments")
        for c in self.m.feat_classes:
            nc = self.p.NaturalClasses.CreateFeatureBased(
                c.name, env_abbreviation(c.name),
                specs=[(self.feat[f], self.sym[s]) for f, s in c.values])
            self.nc[c.id] = nc
            self.note(c.id, nc, "PhNCFeatures")

    def pattern(self, ctxs, constraint):
        out = []
        for c in ctxs:
            if c.kind == "seg":
                out.append(self.Seg(self.seg[c.seg]))
            elif c.kind == "bdry":
                out.append(self.Boundary("+"))
            else:
                out.append(self.NC(self.nc[c.nc],
                                   plus=tuple(constraint(v) for v in c.plus),
                                   minus=tuple(constraint(v) for v in c.minus)))
        return out

    def side(self, template, constraint):
        if template is None:
            return None
        items = self.pattern(template.contexts, constraint)
        if template.initial:
            items.insert(0, self.Boundary("#"))
        if template.final:
            items.append(self.Boundary("#"))
        return items

    def build_phon_rules(self):
        ops = self.p.PhonRules
        for r in self.m.phon_rules:
            rule = ops.Create(r.name)
            ops.SetDirection(rule, {"leftToRightIterative": 0,
                                    "rightToLeftIterative": 1,
                                    "simultaneous": 2}[r.order])
            constraints = {}
            fvars = {v.id: v.feature_id for v in r.variables}

            def constraint(vid, constraints=constraints, fvars=fvars):
                fid = fvars[vid]
                if fid not in constraints:
                    constraints[fid] = ops.MakeConstraint(self.feat[fid])
                return constraints[fid]

            inp = self.pattern(r.input, constraint)
            for i, s in enumerate(r.subrules):
                kw = dict(
                    output_change=self.pattern(s.output, constraint),
                    left_context=self.side(s.left, constraint),
                    right_context=self.side(s.right, constraint))
                if i == 0:
                    ops.WireRule(rule, input_pattern=inp or None, **kw)
                else:
                    ops.AddSubrule(rule, **kw)
                if s.pos_ids or s.required_mpr or s.excluded_mpr:
                    ops.SetSubruleConstraints(
                        rule, i,
                        input_poses=[self.pos[x] for x in s.pos_ids],
                        required_features=[self.mpr[x] for x in s.required_mpr],
                        excluded_features=[self.mpr[x] for x in s.excluded_mpr])
            self.note(r.id, rule, "PhRegularRule")

    # ------------------------------------------------------------ lexicon
    def environment(self, env):
        e = self.p.Environments.Create("env%d" % (self.counts.get("PhEnvironment", 0) + 1))
        self.p.Environments.SetStringRepresentation(
            e, _env_text(env, self.nc_abbrev, self.seg_rep))
        self.counts["PhEnvironment"] = self.counts.get("PhEnvironment", 0) + 1
        return e

    def required_head(self, form, s):
        """A subrule's RequiredHeadFeatures: the affix allomorph's MsEnvFeaturesOA
        (HCLoader.cs 1173-1177)."""
        if s.required_head:
            self.p.Allomorphs.SetRequiredFeatures(form, self.head_spec(s.required_head))

    def attach_envs(self, form, envs):
        for env in envs:
            self.p.Allomorphs.AddPhoneEnv(form, self.environment(env))

    def build_templates(self):
        for t in self.m.templates:
            pos = self.pos[t.pos_id]
            tmpl = self.p.MorphRules.CreateAffixTemplate(pos, t.name)
            self.note(t.name, tmpl, "MoInflAffixTemplate")
            for s in t.slots:
                slot = self.p.POS.CreateAffixSlot(pos, s.name, optional=s.optional)
                # HCLoader lists suffix slots in order and prefix slots outermost
                # first, so a prefix slot goes in at the front.
                self.p.MorphRules.AddSlotToTemplate(
                    tmpl, slot, "prefix" if s.prefix else "suffix",
                    index=0 if s.prefix else None)
                self.note(s.name, slot, "MoInflAffixSlot")
                for rid in s.rule_ids:
                    self.slots.setdefault(rid, []).append(slot)

    def sense_of(self, entry, gloss):
        sense = self.p.LexEntry.GetSenses(entry)[0]
        self.p.Senses.SetGloss(sense, gloss)
        return sense

    def process_spec(self, proc):
        """The ``CreateAffixProcess`` input and output specs of a parsed process."""
        def element(c):
            if c.kind == "seg":
                return self.Seg(self.seg[c.seg])
            if c.kind == "bdry":
                return self.Boundary("+")
            return self.NC(self.nc[c.nc])

        parts = []
        for part in proc.inputs:
            if part.kind == "any":
                parts.append(self.AnyPart())
            elif part.kind == "ctx":
                parts.append(element(part.items[0]))
            elif part.kind == "seq":
                parts.append([element(c) for c in part.items])
            else:
                parts.append(self.IterationPart(element(part.items[0]), part.min, part.max))
        actions = []
        for a in proc.outputs:
            if a.kind == "copy":
                actions.append(self.CopyInput(a.index))
            elif a.kind == "insert":
                actions.append(self.InsertPhones(
                    [self.Boundary("+") if k == "bdry" else self.seg[v] for k, v in a.items]))
            elif a.kind == "insertnc":
                actions.append(self.InsertNC(self.nc[a.nc]))
            else:
                actions.append(self.ModifyInput(a.index, self.nc[a.nc]))
        return parts, actions

    def build_affix_rules(self):
        for rule in self.m.morph_rules.values():
            subs = rule.subrules
            gloss = rule.gloss or rule.morpheme_id or rule.id
            direction = rule.direction if rule.is_process else subs[0].prefix
            kind = "infix" if direction is None else ("prefix" if direction else "suffix")
            # HCLoader emits alternate forms before the lexeme form, so the LAST
            # subrule is the lexeme form and the earlier ones alternates in order.
            last = subs[-1]
            if not rule.is_process:
                forms = [affix_form(s.shape, direction) for s in subs]
                entry = self.p.LexEntry.Create(forms[-1], kind)
            elif last.process is None:
                entry = self.p.LexEntry.Create(affix_form(last.shape, last.prefix), kind)
            else:
                # An affix process cannot be the lexeme form of a new entry, and a leftover
                # placeholder form would load as one more subrule: clear the placeholder
                # (no alternates yet, so the lexeme form is simply emptied); the process
                # created next becomes the lexeme form (CreateAffixProcess).
                entry = self.p.LexEntry.Create(rule.name or rule.id, kind)
                self.p.Allomorphs.Delete(entry.LexemeFormOA)
            sense = self.sense_of(entry, gloss)
            pos = self.pos.get(rule.required_pos)
            if rule.derivational:
                msa = self.p.MSA.CreateDerivAff(
                    sense, pos, self.pos.get(rule.output_pos))
            else:
                msa = self.p.MSA.CreateInflAff(sense, pos, self.slots.get(rule.id))
            for mid in subs[0].required_mpr:
                self.p.MSA.AddExceptionFeature(msa, self.mpr[mid], "from")
            if rule.derivational:
                # a derivational MSA holds one From and one To class and the To exception
                # features, shared by every allomorph (HCLoader.cs 995-1007)
                if subs[0].required_classes:
                    self.p.MSA.SetDerivInflectionClass(
                        msa, self.mpr[subs[0].required_classes[0]], "from")
                for mid in subs[0].out_mpr:
                    if self.m.mpr_kind[mid] == "class":
                        self.p.MSA.SetDerivInflectionClass(msa, self.mpr[mid], "to")
                    else:
                        self.p.MSA.AddExceptionFeature(msa, self.mpr[mid], "to")
            self.rule_head_features(rule, msa)
            self.msa[rule.id] = msa
            if rule.is_process:
                if last.process is not None:
                    self.allo[last.id] = self.add_process_form(entry, last)
                    # HCLoader names the rule by the entry's headword (the lexeme form's
                    # text); a process has none of its own, so give it the rule's name.
                    self.p.Allomorphs.SetForm(entry.LexemeFormOA, rule.name or rule.id)
                else:
                    self.attach_envs(entry.LexemeFormOA, last.environments)
                    self.required_head(entry.LexemeFormOA, last)
                    self.allo[last.id] = entry.LexemeFormOA
                    self.note(last.id, entry.LexemeFormOA, "MoAffixAllomorph")
                for s in subs[:-1]:
                    self.allo[s.id] = self.add_process_form(entry, s)
                if entry.LexemeFormOA is None or \
                        entry.LexemeFormOA.Guid != self.allo[last.id].Guid:
                    raise RuntimeError("rule %s: the last subrule is not the lexeme form"
                                       % rule.id)
                self.note(rule.id, entry, "LexEntry")
                continue
            lexeme = entry.LexemeFormOA
            for i, s in enumerate(subs):
                if i == len(subs) - 1:
                    form = lexeme
                else:
                    form = self.p.Allomorphs.Create(entry, forms[i], kind)
                    self.note(s.id, form, "MoAffixAllomorph")
                self.attach_envs(form, s.environments)
                self.required_head(form, s)
                self.allo[s.id] = form
            self.note(rule.id, entry, "LexEntry")
            self.note(subs[-1].id, lexeme, "MoAffixAllomorph")
        self.attach_allomorph_classes()

    def attach_allomorph_classes(self):
        """The inflection classes an inflectional affix's allomorphs need: each form's own
        InflectionClassesRC (HCLoader.cs 1145, 1163-1172; read for an inflectional MSA only,
        a derivational one takes its From class from the MSA, see build_affix_rules)."""
        for rule in self.m.morph_rules.values():
            if rule.derivational:
                continue
            for s in rule.subrules:
                for c in s.required_classes:
                    self.p.Allomorphs.AddInflectionClass(self.allo[s.id], self.mpr[c])

    def rule_head_features(self, rule, msa):
        """RequiredHeadFeatures / OutputHeadFeatures / requiredStemName of a rule, in the
        field HCLoader reads: a derivational affix's FromMsFeaturesOA, ToMsFeaturesOA and
        FromStemNameRA (cs 982-993, 1009-1011); an inflectional affix's InflFeatsOA, read
        as the required structure (cs 1034-1040)."""
        if rule.derivational:
            if rule.required_head:
                self.p.MSA.SetDerivFromFeatures(msa, self.head_spec(rule.required_head))
            if rule.output_head:
                self.p.MSA.SetDerivToFeatures(msa, self.head_spec(rule.output_head))
            if rule.required_stem_name is not None:
                self.p.MSA.SetDerivFromStemName(msa, self.stem_name[rule.required_stem_name])
        elif rule.required_head:
            self.p.MSA.SetInflAffFeatures(msa, self.head_spec(rule.required_head))

    def add_process_form(self, entry, s):
        """One subrule of a process rule as an alternate form of ``entry``."""
        if s.process is None:                   # a plain affix subrule inside a process rule
            form = self.p.Allomorphs.Create(
                entry, affix_form(s.shape, s.prefix), "prefix" if s.prefix else "suffix")
            self.attach_envs(form, s.environments)
            self.required_head(form, s)
            self.note(s.id, form, "MoAffixAllomorph")
            return form
        parts, actions = self.process_spec(s.process)
        morph = {"prefix": "prefix", "suffix": "suffix"}.get(s.process.redup, "infix")
        form = self.p.Allomorphs.CreateAffixProcess(entry, parts, actions, morphType=morph)
        self.note(s.id, form, "MoAffixProcess")
        return form

    def build_entries(self):
        for e in self.m.entries:
            gloss = e.gloss or e.morpheme_id or e.id
            last = e.allomorphs[-1]
            entry = self.p.LexEntry.Create(last.shape, "stem")
            sense = self.sense_of(entry, gloss)
            msa = self.p.MSA.CreateStem(sense, self.pos.get(e.pos_id))
            for mid in e.mpr_ids:
                self.p.MSA.AddExceptionFeature(msa, self.mpr[mid], "from")
            if e.infl_class is not None:
                self.p.MSA.SetInflectionClass(msa, self.mpr[e.infl_class])
            if e.assigned_head:
                self.p.MSA.SetStemFeatures(msa, self.head_spec(e.assigned_head))
            self.msa[e.id] = msa
            for a in e.allomorphs[:-1]:
                form = self.p.Allomorphs.Create(entry, a.shape, "stem")
                self.attach_envs(form, a.environments)
                self.stem_name_of(form, a)
                self.allo[a.id] = form
                self.note(a.id, form, "MoStemAllomorph")
            self.attach_envs(entry.LexemeFormOA, last.environments)
            self.stem_name_of(entry.LexemeFormOA, last)
            self.allo[last.id] = entry.LexemeFormOA
            self.note(last.id, entry.LexemeFormOA, "MoStemAllomorph")
            self.note(e.id, entry, "LexEntry")

    def stem_name_of(self, form, a):
        """An allomorph's stemName: IMoStemAllomorph.StemNameRA (HCLoader.cs 880-882)."""
        if a.stem_name is not None:
            self.p.Allomorphs.SetStemName(form, self.stem_name[a.stem_name])

    def build_cooccurrence(self):
        for i, c in enumerate(self.m.morpheme_co):
            ph = self.p.MorphRules.CreateAdhocProhibition(
                "Morpheme", items=[self.msa[x] for x in [c.primary] + c.others],
                adjacency=ADJACENCY[c.adjacency], disabled=not c.active)
            self.note("morphemeCoOccurrence[%d]" % i, ph, "MoMorphAdhocProhib")
        for i, c in enumerate(self.m.allomorph_co):
            ph = self.p.MorphRules.CreateAdhocProhibition(
                "Allomorph", items=[self.allo[x] for x in [c.primary] + c.others],
                adjacency=ADJACENCY[c.adjacency], disabled=not c.active)
            self.note("allomorphCoOccurrence[%d]" % i, ph, "MoAlloAdhocProhib")

    # ------------------------------------------------------ compound rules
    def build_compound_rules(self):
        """Compound rules, authored with the fx-06 API.

        HCLoader writes its two POS-less default compounding rules only when the project has
        NO compound rule and NoDefaultCompounding is unset (HCLoader.cs 248-250). The importer
        always sets NoDefaultCompounding (``build_parameters``), so a grammar without compound
        rules gets none, and a grammar that spells default-shaped rules gets exactly those, as
        authored rules."""
        P = self.p.MorphRules
        self.max_apps = {}
        for c in self.m.compound_rules:
            def pos(i):
                return self.pos[i] if i is not None else None
            mpr = lambda ids: [self.mpr[x] for x in ids]
            if c.exo:
                # IMoExoCompound: the head is the right-hand member (HCLoader.cs 1971-2049)
                rule = P.CreateCompoundRule(
                    c.name, endocentric=False, left_pos=pos(c.left_pos),
                    right_pos=pos(c.right_pos), result_pos=pos(c.result_pos),
                    head_prod_restrictions=mpr(c.right_mpr) or None,
                    nonhead_prod_restrictions=mpr(c.left_mpr) or None)
                kind = "MoExoCompound"
            else:
                head_mpr, nonhead_mpr = ((c.right_mpr, c.left_mpr) if c.head_last
                                         else (c.left_mpr, c.right_mpr))
                rule = P.CreateCompoundRule(
                    c.name, endocentric=True, head_last=c.head_last,
                    left_pos=pos(c.left_pos), right_pos=pos(c.right_pos),
                    result_pos=pos(c.result_pos),
                    head_prod_restrictions=mpr(head_mpr) or None,
                    nonhead_prod_restrictions=mpr(nonhead_mpr) or None)
                kind = "MoEndoCompound"
                if c.max_apps != 1:
                    self.max_apps[str(rule.Guid)] = c.max_apps
            if c.out_class is not None:
                # the output MSA's inflection class, written as the compound's output MPR
                # feature (HCLoader.cs 1949-1950, 2011, 2038)
                P.SetCompoundMsa(rule, "result", inflection_class=self.mpr[c.out_class])
            if not c.active:
                P.SetDisabled(rule, True)
            for i in c.ids:
                self.guids[i] = str(rule.Guid)
            self.counts[kind] = self.counts.get(kind, 0) + 1

    def build_parameters(self):
        # NoDefaultCompounding: see build_compound_rules.
        self.p.ParserParameters.SetParameters(
            hc={"NoDefaultCompounding": True, "AcceptUnspecifiedGraphemes": False},
            compound_rules=self.max_apps or None)

    def run(self):
        self.build_pos_and_features()
        self.build_head_features()
        self.build_stem_names()
        self.build_phonemes()
        self.build_phon_rules()
        self.build_templates()
        self.build_affix_rules()
        self.build_compound_rules()
        self.build_entries()
        self.build_cooccurrence()
        self.build_parameters()


def ImportHermitCrabGrammar(grammar_xml_path, project_dir, name,
                            vernacular_ws="en", analysis_ws="en"):
    """
    Create a FieldWorks project ``<project_dir>/<name>/<name>.fwdata`` from a
    HermitCrabInput ``grammar.xml``.

    Args:
        grammar_xml_path (str): The grammar.xml (HermitCrabInput DTD).
        project_dir (str): The Projects folder to create the project in.
        name (str): Project name (folder and file stem).
        vernacular_ws (str): Default vernacular writing system tag.
        analysis_ws (str): Default analysis writing system tag.

    Returns:
        dict: ``{"project": fwdata path, "name": str, "counts": {class: n},
        "guid_map": {grammar id: guid}, "unmapped": [str]}``. ``guid_map`` is the
        shape ``verify-parity --guid-map`` reads.

    Raises:
        HermitCrabImportRefusal: An unsupported construct (its message starts
            with the element path). Nothing was written.
        Exception: Any failure while writing; the half-made project folder has
            been deleted.

    Example:
        >>> report = ImportHermitCrabGrammar("grammar.xml", "/tmp/Projects", "G")
        >>> report["counts"]["PhPhoneme"]
        4

    Notes:
        Strata layouts, metathesis rules, circumfix and other affix-process
        outputs, foot features, realizational rules and enclitics are
        refused by name; see ``docs/HERMITCRAB_IMPORT.md``.
    """
    FLExProject, flexicon_initialize = _runtime()

    model = parse_grammar(grammar_xml_path)       # refusals happen here, before any write
    flexicon_initialize()
    folder = os.path.join(project_dir, name)
    existed = os.path.exists(folder)
    project = FLExProject.CreateProject(
        name, project_dir, vernacular_ws=vernacular_ws, analysis_ws=analysis_ws)
    try:
        imp = _Importer(project, model)
        imp.run()
        # The save is part of the all-or-nothing contract: a failing close removes
        # the project like a failing write.
        project.CloseProject()
    except BaseException as err:
        _discard(project, folder, existed, err)
        raise
    path = os.path.join(folder, name + ".fwdata")
    return {"project": path, "name": name, "counts": imp.counts,
            "guid_map": imp.guids, "unmapped": list(model.unmapped)}


def _runtime():
    """The FieldWorks-backed pieces, imported on first use so that importing this
    module (and the parser) never loads the .NET runtime."""
    from flexicon import FLExProject
    from flexicon.code import FLExInit
    return FLExProject, FLExInit.FLExInitialize


def _discard(project, folder, existed, original):
    """Remove the half-made project after ``original`` was raised.

    A failure while closing or deleting must not replace ``original`` (the root
    cause the person needs to see): it is logged and attached to ``original`` as a
    note, and ``original`` propagates. A folder that existed before the import is
    never deleted.
    """
    problems = []
    try:
        project.CloseProject()
    except Exception as close_err:  # noqa: BLE001 - cleanup must not mask the cause
        problems.append("closing the half-made project failed: %s: %s"
                        % (type(close_err).__name__, close_err))
    if not existed:
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            pass
        except OSError as rm_err:
            problems.append("removing %s failed: %s" % (folder, rm_err))
    for problem in problems:
        logger.warning("HermitCrab import cleanup: %s", problem)
        if hasattr(original, "add_note"):
            original.add_note("cleanup: " + problem)


def main(argv=None):
    import argparse
    import json
    ap = argparse.ArgumentParser(prog="python -m flexicon.importers.hermitcrab")
    ap.add_argument("grammar_xml")
    ap.add_argument("out_dir", help="the Projects folder to create the project in")
    ap.add_argument("--name", help="project name (default: the grammar's folder name)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    name = args.name or os.path.basename(
        os.path.dirname(os.path.abspath(args.grammar_xml))) or "HermitCrabImport"
    try:
        report = ImportHermitCrabGrammar(args.grammar_xml, args.out_dir, name)
    except HermitCrabImportRefusal as e:
        print("REFUSED %s" % e, file=sys.stderr)
        return EXIT_REFUSED
    except Exception as e:  # noqa: BLE001 - report and exit non-zero
        print("FAILED %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return EXIT_FAILED
    for note in report["unmapped"]:
        print("NOTE unmapped: %s" % note, file=sys.stderr)
    out = os.path.join(args.out_dir, name, "author-response.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"guidMap": report["guid_map"], "authored": report["counts"],
                   "unmapped": report["unmapped"]}, fh, indent=1)
    print("OK %s" % report["project"])
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
