"""Validate real v1 N-Triples and single-fault mutations with SHACL Core."""
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "ontology/v1"
sys.path.insert(0, str(ROOT / "ontology-extraction/scripts"))
import rdf_export as rdf

REQUIRED = os.environ.get("ONTOLOGYEX_REQUIRE_SHACL") == "1"
AVAILABLE = all(importlib.util.find_spec(name) for name in ("pyshacl", "rdflib"))
if REQUIRED or AVAILABLE:
    from pyshacl import validate
    from rdflib import Graph, Literal, Namespace, URIRef
    from rdflib.namespace import OWL, PROV, RDF, RDFS, SH

    KIND = Namespace(rdf.BASE + "kind:")
    EDGE = Namespace(rdf.BASE + "edge:")
    ATTR = Namespace(rdf.BASE + "attr:")


@unittest.skipUnless(AVAILABLE, "install examples/sparql/requirements-validation.txt")
class OntologyShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shapes = Graph().parse(PROFILE / "shapes.ttl", format="turtle")
        cls.vocabulary = Graph().parse(PROFILE / "vocabulary.ttl", format="turtle")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        subprocess.run([sys.executable, str(ROOT / "examples/payments-domain/demo.py"),
                        "--out", str(cls.root / "demo")], check=True, stdout=subprocess.DEVNULL)
        cls.skill = cls.root / "demo/v1/payments-domain"
        cls.graph = Graph().parse(data=rdf.export([cls.skill]), format="nt")

    def test_vocabulary_and_shapes_cover_the_export(self):
        classes = {KIND[name] for name in rdf.KINDS}
        # SUPPORTED_BY reuses PROV. Only local predicates belong in the vocabulary.
        props = {EDGE[name] for name in rdf.RELATIONS - {"SUPPORTED_BY"}}
        props.update(p for p in self.graph.predicates() if str(p).startswith(ATTR))
        self.assertEqual(set(self.vocabulary.subjects(RDF.type, RDFS.Class)), classes)
        self.assertEqual(set(self.vocabulary.subjects(RDF.type, RDF.Property)), props)
        self.assertEqual(set(self.shapes.objects(None, SH.targetClass)), classes)
        for term in classes | props:
            self.assertTrue(self.vocabulary.value(term, RDFS.label), term)
            self.assertTrue(self.vocabulary.value(term, RDFS.comment), term)
        for predicate in props | {PROV.wasDerivedFrom}:
            self.assertIn((None, SH.path, predicate), self.shapes)
            self.assertIn((None, SH.targetSubjectsOf, predicate), self.shapes)
        for axiom in (RDFS.domain, RDFS.range, RDFS.subClassOf, OWL.sameAs):
            self.assertNotIn((None, axiom, None), self.vocabulary)

    def assertConforms(self, data, **kwargs):
        ok, _, report = validate(data, shacl_graph=self.shapes, inference="none", **kwargs)
        self.assertTrue(ok, report)

    def test_payments_and_meta_shapes(self):
        self.assertConforms(self.graph, meta_shacl=True)
        self.assertEqual(set(self.graph.objects(None, ATTR.iri)),
                         {Literal("https://schema.org/Person"), Literal("https://schema.org/Intangible")})
        self.assertNotIn((None, OWL.sameAs, None), self.graph)
        v2 = self.root / "demo/v2/payments-domain"
        self.assertConforms(Graph().parse(data=rdf.export([v2]), format="nt"))

    def test_composed_with_pinned_cachetools_source(self):
        try:
            version = importlib.metadata.version("cachetools")
        except importlib.metadata.PackageNotFoundError:
            version = None
        if version != "7.1.4":
            self.skipTest("install examples/cachetools-domain/requirements-case.txt")
        path = self.root / "cachetools"
        summary = subprocess.check_output([sys.executable, str(ROOT / "examples/cachetools-domain/case.py"),
                                           "--out", str(path)])
        skill = Path(json.loads(summary)["candidate"])
        self.assertConforms(Graph().parse(data=rdf.export([self.skill, skill]), format="nt"))

    def assertViolation(self, data, subject, constraint):
        ok, results, report = validate(data, shacl_graph=self.shapes, inference="none")
        self.assertFalse(ok, report)
        violations = results.subjects(SH.sourceConstraintComponent, constraint)
        self.assertIn(subject, {results.value(r, SH.focusNode) for r in violations}, report)

    def test_empty_graph_cannot_pass_vacuously(self):
        self.assertViolation(Graph(), KIND.task, SH.MinCountConstraintComponent)

    def test_invalid_exports_report_offending_node(self):
        def first(kind):
            return next(self.graph.subjects(RDF.type, kind))

        evidence, rule, task = first(KIND.evidence), first(KIND.rule), first(KIND.task)
        end = self.graph.value(evidence, ATTR.end_line)
        for node, predicate, value, constraint in (
            (evidence, ATTR.sha256, Literal("z" * 64), SH.PatternConstraintComponent),
            (evidence, ATTR.start_line, Literal(int(end) + 1), SH.LessThanOrEqualsConstraintComponent),
            (evidence, ATTR.start_line, Literal(0), SH.MinInclusiveConstraintComponent),
            (evidence, ATTR.evidence_kind, Literal("guess"), SH.InConstraintComponent),
            (rule, PROV.wasDerivedFrom, None, SH.MinCountConstraintComponent),
            (rule, PROV.wasDerivedFrom, URIRef("urn:missing"), SH.ClassConstraintComponent),
            (rule, EDGE.CONCERNS_TASK, evidence, SH.ClassConstraintComponent),
            (rule, ATTR.status, Literal("approved"), SH.InConstraintComponent),
            (rule, ATTR.executable, Literal("true"), SH.DatatypeConstraintComponent),
            (rule, RDF.type, None, SH.MinCountConstraintComponent),
            (task, ATTR.execution_authorized, Literal(True), SH.ClosedConstraintComponent),
            (task, PROV.wasDerivedFrom, None, SH.MinCountConstraintComponent),
            (first(KIND.relation), EDGE.DOMAIN, task, SH.ClassConstraintComponent),
            (first(KIND.application_binding), EDGE.BINDS_TO, None, SH.MinCountConstraintComponent),
        ):
            with self.subTest(node=node, predicate=predicate, value=value):
                graph = Graph() + self.graph
                graph.remove((node, predicate, None))
                if value is not None:
                    graph.add((node, predicate, value))
                self.assertViolation(graph, node, constraint)

    def test_contract_coverage_and_distinct_citations(self):
        graph = Graph() + self.graph
        gap = next(graph.subjects(RDF.type, KIND.unknown))
        task = graph.value(gap, EDGE.CONCERNS_TASK)
        graph.remove((gap, PROV.wasDerivedFrom, None))
        self.assertConforms(graph)  # An explicit unknown can have no evidence.
        graph.remove((gap, None, None))
        self.assertViolation(graph, task, SH.MinCountConstraintComponent)

        conflict = URIRef(str(gap).replace("%3Aunknown%3A", "%3Aconflict%3A"))
        for pred, obj in self.graph.predicate_objects(gap):
            graph.add((conflict, pred, KIND.conflict if pred == RDF.type else obj))
        self.assertViolation(graph, conflict, SH.MinCountConstraintComponent)
        second = next(e for e in graph.subjects(RDF.type, KIND.evidence)
                      if (conflict, PROV.wasDerivedFrom, e) not in graph)
        graph.add((conflict, PROV.wasDerivedFrom, second))
        self.assertConforms(graph)
