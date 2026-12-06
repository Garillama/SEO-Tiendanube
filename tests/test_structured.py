import json
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from audits.models import CrawlRecord, Finding
from audits.services import enqueue_diagnosis
from diagnostics.engine import analyze
from diagnostics.structured_vocabulary import subclass, vocabulary
from tests.test_audits import AuditFixture, KEY
from tests.test_diagnostics import ROOT, healthy, record

PDP = ROOT + "productos/producto/"


def block(value):
    return '<script type="application/ld+json">' + json.dumps(value, ensure_ascii=True) + '</script>'


def product(price="99.90", currency="MXN"):
    return {"@context": "https://schema.org", "@type": "Product", "@id": PDP + "#product", "url": PDP,
        "name": "Producto de prueba", "image": ROOT + "imagen.webp",
        "offers": {"@type": "Offer", "@id": PDP + "#offer", "price": price, "priceCurrency": currency, "availability": "http://schema.org/InStock"}}


def inspect(value, url=PDP):
    body = value if isinstance(value, str) else block(value)
    facts, findings = analyze(record(healthy(url=url, extra_head=body), url=url))
    return facts["structured_data"], findings


class StructuredEngineTests(SimpleTestCase):
    def test_vocab_index_is_checked_and_preserves_inheritance(self):
        index, metadata = vocabulary()
        self.assertGreater(len(index["properties"]), 1000)
        self.assertEqual(metadata["license"], "CC-BY-SA-3.0")
        self.assertTrue(subclass(["ProductGroup"], "Product"))
        self.assertTrue(subclass(["OnlineStore"], "Organization"))

    def test_product_preserves_offer_relationship_and_separate_validation_layers(self):
        data, findings = inspect(product())
        self.assertEqual(data["entities_count"], 2)
        self.assertEqual(data["relationships_count"], 1)
        self.assertEqual(data["primary_id"], PDP + "#product")
        self.assertFalse(any(value["code"].startswith("schema_") for value in findings))
        self.assertEqual(data["layers"]["jsonld_expansion"], "not_performed")
        self.assertEqual(data["layers"]["rich_results_test"], "not_run")
        self.assertEqual(data["layers"]["commercial_consistency"], "not_verified")

    def test_graph_and_multiple_blocks_merge_complementary_ids_without_a_duplicate_error(self):
        value = {"@context": "https://schema.org", "@graph": [
            {"@type": "Organization", "@id": ROOT + "#org", "name": "Tienda"},
            {"@type": "WebPage", "@id": PDP + "#page", "url": PDP, "mainEntity": {"@id": PDP + "#product"}},
            {"@type": "BreadcrumbList", "@id": PDP + "#crumbs"}, product(),
        ]}
        data, findings = inspect(block(value) + block({"@context": "https://schema.org", "@type": "Organization", "@id": ROOT + "#org", "url": ROOT}))
        organizations = [node for node in data["entities"] if "Organization" in node["types"]]
        self.assertEqual(len(organizations), 1)
        self.assertEqual(len(organizations[0]["sources"]), 2)
        self.assertTrue(any(edge["property"] == "mainEntity" and edge["resolved"] for edge in data["relationships"]))
        self.assertNotIn("schema_duplicate_keys", {value["code"] for value in findings})

    def test_invalid_json_and_duplicate_keys_have_distinct_states(self):
        raw = '<script type="application/ld+json">{"@type":"Product",}</script>'
        data, findings = inspect(raw)
        self.assertEqual(data["blocks"][0]["status"], "invalid_json")
        self.assertIn("schema_json_invalid", {value["code"] for value in findings})
        data, findings = inspect('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"A","name":"B"}</script>')
        self.assertEqual(data["blocks"][0]["status"], "duplicate_keys")
        self.assertEqual(data["entities_count"], 0)
        self.assertNotIn("schema_json_invalid", {value["code"] for value in findings})

    def test_non_json_constants_are_rejected_but_finite_reader_limits_are_not_syntax_errors(self):
        data, findings = inspect('<script type="application/ld+json">{"price":NaN}</script>')
        self.assertIn("schema_json_invalid", {value["code"] for value in findings})
        data, findings = inspect('<script type="application/ld+json">{"price":1e9999}</script>')
        self.assertEqual(data["blocks"][0]["status"], "limited")
        self.assertNotIn("schema_json_invalid", {value["code"] for value in findings})

    def test_unknown_remote_context_is_not_fetched_or_treated_as_schema_org(self):
        value = product()
        value["@context"] = "https://169.254.169.254/latest/meta-data/"
        with patch("urllib.request.urlopen") as network:
            data, findings = inspect(value)
        network.assert_not_called()
        self.assertGreater(data["unsupported_contexts"], 0)
        self.assertEqual(data["profiles"], [])
        self.assertNotIn("schema_unknown_type", {value["code"] for value in findings})

    def test_unbound_schema_prefix_is_not_silently_treated_as_schema_org(self):
        value = {"@type": "schema:Product", "@id": PDP + "#unbound", "name": "Producto de prueba"}
        data, findings = inspect(value)
        self.assertEqual(data["profiles"], [])
        self.assertIn("schema:Product", data["entities"][0]["types"])

    def test_explicit_null_context_does_not_inherit_schema_meaning(self):
        value = {"@context": "https://schema.org", "@graph": [{"@context": None, "@type": "Product", "name": "Other"}]}
        data, findings = inspect(value)
        self.assertEqual(data["unsupported_contexts"], 1)

    def test_inline_vocab_prefix_is_not_confused_with_the_official_context_document_url(self):
        for vocab in ["https://schema.org", None]:
            value = product()
            value["@context"] = {"@vocab": vocab}
            data, findings = inspect(value)
            self.assertEqual(data["profiles"], [])
            self.assertGreater(data["unsupported_contexts"], 0)
        value["@context"] = {"@vocab": "https://schema.org/"}
        data, findings = inspect(value)
        self.assertTrue(data["profiles"])
        for prefix in [{"@id": "https://schema.org/"}, [], None]:
            value["@context"] = {"@vocab": "https://schema.org/", "schema": prefix}
            data, findings = inspect(value)
            self.assertEqual(data["profiles"], [])
            self.assertGreater(data["unsupported_contexts"], 0)

    def test_http_schema_terms_and_numeric_price_strings_are_accepted(self):
        value = product()
        value["@context"] = "http://schema.org/"
        data, findings = inspect(value)
        self.assertNotIn("schema_google_subset", {value["code"] for value in findings})
        self.assertNotIn("schema_availability_review", {value["code"] for value in findings})

    def test_zero_price_is_different_for_snippets_and_merchant_listings(self):
        data, findings = inspect(product(price=0))
        statuses = {profile["profile"]: profile["status"] for profile in data["profiles"]}
        self.assertEqual(statuses["Fragmentos de producto"], "checked_subset_only")
        self.assertEqual(statuses["Fichas de comerciantes"], "required_subset_not_met")

    def test_empty_image_value_is_not_treated_as_a_satisfied_merchant_requirement(self):
        value = product()
        value["image"] = ""
        data, findings = inspect(value)
        merchant = next(profile for profile in data["profiles"] if profile["profile"] == "Fichas de comerciantes")
        self.assertIn("Product.image", merchant["missing"])

    def test_aggregate_offer_is_not_silently_converted_to_variants_or_merchant_offer(self):
        value = product()
        value["offers"] = {"@type": "AggregateOffer", "lowPrice": "10.00", "highPrice": "20.00", "priceCurrency": "MXN"}
        data, findings = inspect(value)
        statuses = {profile["profile"]: profile["status"] for profile in data["profiles"]}
        self.assertEqual(statuses["Fragmentos de producto"], "checked_subset_only")
        self.assertEqual(statuses["Fichas de comerciantes"], "required_subset_not_met")
        self.assertFalse(any("ProductGroup" in node["types"] for node in data["entities"]))

    def test_active_price_wins_over_a_strikethrough_price_specification(self):
        value = product()
        value["offers"]["priceSpecification"] = {"@type": "UnitPriceSpecification", "price": "199.90", "priceType": "https://schema.org/StrikethroughPrice"}
        data, findings = inspect(value)
        self.assertNotIn("schema_google_subset", {value["code"] for value in findings})

    def test_formatted_price_is_a_google_review_not_a_json_error(self):
        data, findings = inspect(product(price="$1,299.00"))
        codes = {value["code"] for value in findings}
        self.assertIn("schema_google_subset", codes)
        self.assertNotIn("schema_json_invalid", codes)
        self.assertEqual(data["blocks"][0]["status"], "parsed")

    def test_related_product_first_is_not_used_as_the_main_entity(self):
        related = product()
        related.update({"@id": ROOT + "otro/#product", "url": ROOT + "otro/", "name": "Otro"})
        related["offers"]["@id"] = ROOT + "otro/#offer"
        data, findings = inspect([related, product()])
        self.assertEqual(data["primary_id"], PDP + "#product")
        self.assertNotIn("schema_name_context", {value["code"] for value in findings})

    def test_collection_cards_do_not_get_individual_product_profile_failures(self):
        value = {"@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "@id": ROOT + "#collection", "url": ROOT},
            {"@type": "Product", "url": ROOT + "productos/a/", "name": "A"},
            {"@type": "Product", "url": ROOT + "productos/b/", "name": "B"},
        ]}
        data, findings = inspect(value, url=ROOT)
        self.assertTrue(data["collection_context"])
        self.assertEqual(data["profiles"], [])
        self.assertNotIn("schema_google_subset", {value["code"] for value in findings})

    def test_product_group_keeps_variant_edges_without_forcing_group_on_other_products(self):
        value = {"@context": "https://schema.org", "@type": "ProductGroup", "@id": PDP + "#group", "url": PDP, "name": "Producto de prueba", "productGroupID": "G1", "variesBy": ["https://schema.org/color"],
            "hasVariant": [{"@type": "Product", "@id": PDP + "#red", "name": "Rojo", "color": "rojo"}]}
        data, findings = inspect(value)
        self.assertEqual(data["primary_id"], PDP + "#group")
        self.assertTrue(any(edge["property"] == "hasVariant" for edge in data["relationships"]))
        self.assertEqual(data["profiles"][0]["status"], "requires_review")

    def test_group_varies_by_is_checked_against_its_google_profile_not_universal_schema_rules(self):
        value = {"@context": "https://schema.org", "@type": "ProductGroup", "url": PDP, "name": "Producto de prueba", "variesBy": "https://schema.org/volume"}
        data, findings = inspect(value)
        self.assertIn("schema_google_group_subset", {value["code"] for value in findings})
        self.assertEqual(data["blocks"][0]["status"], "parsed")

    def test_subtype_is_not_assumed_to_have_full_google_product_support(self):
        value = {"@context": "https://schema.org", "@type": "Car", "url": PDP, "name": "Producto de prueba"}
        data, findings = inspect(value)
        self.assertEqual(data["profiles"][0]["status"], "requires_review")
        self.assertNotIn("schema_google_subset", {value["code"] for value in findings})

    def test_fragment_and_slash_identity_spellings_are_not_merged(self):
        value = {"@context": "https://schema.org", "@graph": [{"@type": "Organization", "@id": "https://shop.example.com#org"}, {"@type": "Organization", "@id": "https://shop.example.com/#org"}]}
        data, findings = inspect(value)
        self.assertEqual(data["entities_count"], 2)

    def test_same_identity_in_distinct_named_graphs_does_not_create_a_price_conflict(self):
        value = {"@context": "https://schema.org", "@graph": [{"@id": "#a", "@graph": [{"@id": "#offer", "@type": "Offer", "price": "10", "priceCurrency": "MXN"}]}, {"@id": "#b", "@graph": [{"@id": "#offer", "@type": "Offer", "price": "20", "priceCurrency": "MXN"}]}]}
        data, findings = inspect(value)
        self.assertEqual(data["entities_count"], 2)
        self.assertNotIn("schema_offer_conflict", {value["code"] for value in findings})

    def test_same_offer_identity_with_distinct_prices_requests_a_context_review(self):
        value = {"@context": "https://schema.org", "@graph": [{"@id": "#offer", "@type": "Offer", "price": "10", "priceCurrency": "MXN"}, {"@id": "#offer", "@type": "Offer", "price": "20", "priceCurrency": "MXN"}]}
        data, findings = inspect(value)
        self.assertIn("schema_offer_conflict", {value["code"] for value in findings})

    def test_external_reference_can_be_unresolved_without_being_declared_broken(self):
        value = product()
        value["offers"] = {"@id": "https://other.example.com/#offer"}
        data, findings = inspect(value)
        self.assertTrue(all(profile["status"] == "requires_review" for profile in data["profiles"]))
        self.assertTrue(any(not edge["resolved"] for edge in data["relationships"]))

    def test_microdata_nested_scopes_preserve_product_offer_relation(self):
        html = f'<div itemscope itemtype="http://schema.org/Product" itemid="{PDP}#micro"><meta itemprop="name" content="Producto de prueba"><link itemprop="image" href="/imagen.webp"><link itemprop="url" href="{PDP}"><div itemprop="offers" itemscope itemtype="https://schema.org/Offer"><meta itemprop="price" content="99.90"><meta itemprop="priceCurrency" content="MXN"></div></div>'
        data, findings = inspect(html)
        self.assertEqual(data["microdata_items"], 2)
        self.assertEqual(data["blocks_count"], 0)
        self.assertEqual(data["entities_count"], 2)
        self.assertTrue(any(edge["property"] == "offers" and edge["resolved"] for edge in data["relationships"]))
        self.assertNotIn("schema_google_subset", {value["code"] for value in findings})

    def test_microdata_does_not_invent_a_binding_for_a_compact_schema_prefix(self):
        data, findings = inspect(f'<div itemscope itemtype="schema:Product" itemid="{PDP}"><meta itemprop="schema:name" content="Producto de prueba"></div>')
        self.assertEqual(data["profiles"], [])
        self.assertEqual(data["unsupported_contexts"], 1)

    def test_itemref_and_rdfa_are_disclosed_without_claiming_complete_expansion(self):
        data, findings = inspect('<div itemscope itemtype="https://schema.org/Product" itemref="external"><span itemprop="name">Producto de prueba</span></div><div typeof="schema:Organization"></div>')
        self.assertTrue(data["limited"])
        self.assertEqual(data["rdfa_items_detected"], 1)
        self.assertEqual(data["profiles"], [])

    def test_no_markup_does_not_mean_markup_is_absent_from_rendered_dom(self):
        data, findings = inspect("")
        self.assertEqual(data["entities_count"], 0)
        self.assertEqual(data["layers"]["json_syntax"], "not_assessed")
        self.assertFalse(any(value["code"] == "schema_missing" for value in findings))

    def test_large_block_is_limited_without_interpreting_partial_values(self):
        value = product()
        value["description"] = "x" * (256 * 1024)
        data, findings = inspect(value)
        self.assertEqual(data["blocks"][0]["status"], "limited")
        self.assertEqual(data["profiles"], [])


@skipUnless(settings.DB_ENGINE == "postgresql", "La cola requiere PostgreSQL")
@override_settings(TIENDANUBE_ENCRYPTION_KEY=KEY)
class StructuredPersistenceTests(AuditFixture):
    def test_saved_analysis_persists_structured_facts_and_escapes_text_in_the_panel(self):
        from audits.worker import claim_next, run_job, worker_lock
        job = self.create_job()
        job.kind, job.status = "crawl", "succeeded"
        job.save()
        value = product()
        value["brand"] = {"@type": "Thing", "name": "<img src=x onerror=alert(1)>"}
        CrawlRecord.objects.create(job=job, url=PDP, resource="page", status_code=200, outcome="received", body=healthy(url=PDP, extra_head=block(value)))
        analysis, _ = enqueue_diagnosis(self.admin, self.project.pk, job.pk)
        with worker_lock() as guard, patch("crawler.process.subprocess.Popen") as network:
            run_job(guard, claim_next(guard))
        network.assert_not_called()
        analysis.refresh_from_db()
        self.assertEqual(analysis.status, "succeeded")
        self.assertGreater(analysis.summary["diagnostic"]["structured_entities"], 0)
        self.assertTrue(Finding.objects.filter(diagnostic__job=analysis, category="structured", code="schema_brand_range").exists())
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("audit_diagnostics", args=[self.project.pk, analysis.pk]), {"category": "structured"})
        self.assertContains(response, "Datos estructurados de esta captura")
        self.assertNotContains(response, "<img src=x onerror=alert(1)>")
        self.assertContains(response, "&lt;img")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("audit_diagnostics", args=[self.project.pk, analysis.pk])).status_code, 404)
