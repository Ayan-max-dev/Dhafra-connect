import os
import re
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
TEMP = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(TEMP.name) / "analytics-test.sqlite")
os.environ["UPLOAD_DIR"] = str(Path(TEMP.name) / "uploads")
os.environ["SECRET_KEY"] = "analytics-tests-only"
sys.path.insert(0, str(ROOT))

import app as app_module
from feat_biz import analytics_for


def graph_values(svg):
    return [int(value) for value in re.findall(r"<title>[^<]*: (\d+)</title>", str(svg))]


class AnalyticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app_module.app.config.update(TESTING=True)
        with app_module.app.app_context():
            cls.today = date.fromisoformat(app_module.q("SELECT date('now')", one=True)[0])
            cls.asof = app_module.q("SELECT datetime('now')", one=True)[0]
            cls.owner_id = app_module.x(
                "INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'owner')",
                ("Analytics Owner", "analytics-owner@test.local", "unused"),
            )
            cls.biz_id = app_module.x(
                "INSERT INTO businesses(owner_id,name,description,category,status,is_demo) VALUES(?,?,?,?,?,0)",
                (cls.owner_id, "Analytics Test Business", "", "Other", "approved"),
            )
            cls.other_biz_id = app_module.x(
                "INSERT INTO businesses(name,description,category,status,is_demo) VALUES(?,?,?,?,0)",
                ("Other Test Business", "", "Other", "approved"),
            )
            cls.empty_biz_id = app_module.x(
                "INSERT INTO businesses(name,description,category,status,is_demo) VALUES(?,?,?,?,0)",
                ("Empty Test Business", "", "Other", "approved"),
            )
            cls.product_id = app_module.x(
                "INSERT INTO products(business_id,name) VALUES(?,?)",
                (cls.biz_id, "Owned product"),
            )
            cls.other_product_id = app_module.x(
                "INSERT INTO products(business_id,name) VALUES(?,?)",
                (cls.other_biz_id, "Other business product"),
            )

            def stamp(days_ago):
                return f"{cls.today - timedelta(days=days_ago):%Y-%m-%d} 00:00:00"

            for index, offset in enumerate((1, 6, 7, 29, 30, 89, 90, 364, 365, 400)):
                vid = "repeat-visitor" if offset in (1, 6) else f"visitor-{index}"
                app_module.x(
                    "INSERT INTO analytics(business_id,kind,vid,is_sim,created) VALUES(?,?,?,?,?)",
                    (cls.biz_id, "view", vid, 0, stamp(offset)),
                )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,is_sim,created) VALUES(?,?,0,?)",
                (cls.biz_id, "view", f"{cls.today + timedelta(days=1):%Y-%m-%d} 00:00:00"),
            )
            for offset in (1, 8, 29, 30, 89, 90, 400):
                app_module.x(
                    "INSERT INTO analytics(business_id,kind,vid,is_sim,created) VALUES(?,?,?,?,?)",
                    (cls.biz_id, "qr", "repeat-qr" if offset in (1, 8) else str(offset), 0, stamp(offset)),
                )
            for offset in (1, 30, 400):
                app_module.x(
                    "INSERT INTO analytics(business_id,kind,ref_id,is_sim,created) VALUES(?,?,?,?,?)",
                    (cls.biz_id, "product_view", cls.product_id, 0, stamp(offset)),
                )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,ref_id,is_sim,created) VALUES(?,?,?,?,?)",
                (cls.biz_id, "product_view", cls.other_product_id, 0, stamp(1)),
            )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,ref_id,is_sim,created) VALUES(?,?,?,?,?)",
                (cls.other_biz_id, "product_view", cls.product_id, 0, stamp(1)),
            )

            for offset in (1, 6, 7, 29, 30, 89, 90, 365, 400):
                app_module.x(
                    "INSERT INTO enquiries(business_id,name,message,is_demo,created) VALUES(?,?,?,0,?)",
                    (cls.biz_id, f"Customer {offset}", "Question", stamp(offset)),
                )
            app_module.x(
                "INSERT INTO enquiries(business_id,name,message,is_demo,created) VALUES(?,NULL,NULL,0,?)",
                (cls.biz_id, stamp(1)),
            )
            app_module.x(
                "INSERT INTO enquiries(business_id,name,message,is_demo,created) VALUES(?,?,?,1,?)",
                (cls.biz_id, "Simulated customer", "Demo message", stamp(1)),
            )
            app_module.x(
                "INSERT INTO enquiries(business_id,name,message,is_demo,created) VALUES(?,?,?,0,?)",
                (cls.other_biz_id, "Other customer", "Other business", stamp(1)),
            )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,is_sim,created) VALUES(?,?,1,?)",
                (cls.biz_id, "view", stamp(1)),
            )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,is_sim,created) VALUES(?,?,1,?)",
                (cls.biz_id, "qr", stamp(1)),
            )
            app_module.x(
                "INSERT INTO analytics(business_id,kind,created) VALUES(?,?,?)",
                (cls.other_biz_id, "view", stamp(1)),
            )
            for offset in (1, 30, 365, 400):
                user_id = app_module.x(
                    "INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'visitor')",
                    (f"Follower {offset}", f"follower-{offset}@test.local", "unused"),
                )
                app_module.x(
                    "INSERT INTO follows(user_id,business_id,created) VALUES(?,?,?)",
                    (user_id, cls.biz_id, stamp(offset)),
                )

    def read_analytics(self, rng):
        with app_module.app.app_context():
            return analytics_for(self.biz_id, rng)

    def test_calendar_boundaries_sources_and_graph_totals(self):
        expected = {
            "7": {"views": 2, "qr": 1, "enquiries": 3, "new_followers": 1},
            "30": {"views": 4, "qr": 3, "enquiries": 5, "new_followers": 1},
            "90": {"views": 6, "qr": 5, "enquiries": 7, "new_followers": 2},
            "all": {"views": 10, "qr": 7, "enquiries": 10, "new_followers": 4},
        }
        expected_product_views = {"7": 1, "30": 1, "90": 2, "all": 3}
        for rng, counts in expected.items():
            with self.subTest(range=rng), app_module.app.app_context():
                actual = analytics_for(self.biz_id, rng)
                self.assertEqual(
                    {key: actual[key] for key in counts},
                    counts,
                    f"Expected {counts}; actual { {key: actual[key] for key in counts} }",
                )
                days = {"7": 7, "30": 30, "90": 90}.get(rng)
                source_where = "business_id=? AND created<=? AND is_sim=0"
                source_args = [self.biz_id, self.asof]
                enquiry_where = "business_id=? AND created<=? AND is_demo=0"
                enquiry_args = [self.biz_id, self.asof]
                if days:
                    start = (self.today - timedelta(days=days - 1)).isoformat()
                    source_where += " AND created>=?"
                    source_args.append(start)
                    enquiry_where += " AND created>=?"
                    enquiry_args.append(start)
                source_counts = {
                    "views": app_module.q(
                        f"SELECT COUNT(*) FROM analytics WHERE {source_where} AND kind='view'",
                        source_args,
                        one=True,
                    )[0],
                    "qr": app_module.q(
                        f"SELECT COUNT(*) FROM analytics WHERE {source_where} AND kind='qr'",
                        source_args,
                        one=True,
                    )[0],
                    "enquiries": app_module.q(
                        f"SELECT COUNT(*) FROM enquiries WHERE {enquiry_where}",
                        enquiry_args,
                        one=True,
                    )[0],
                }
                self.assertEqual(
                    source_counts,
                    {key: counts[key] for key in source_counts},
                    f"{rng}: expected source rows {counts}, actual source rows {source_counts}",
                )
                product_views = {row["name"]: row["n"] for row in actual["top_products"]}
                self.assertEqual(
                    product_views,
                    {"Owned product": expected_product_views[rng]},
                    f"{rng}: expected product views {expected_product_views[rng]}, actual {product_views}",
                )
                for chart, metric in (("views", "views"), ("qr", "qr"), ("enq", "enquiries")):
                    graph_total = sum(graph_values(actual["charts"][chart]))
                    self.assertEqual(
                        graph_total,
                        actual[metric],
                        f"{rng} {chart}: expected graph total {actual[metric]}, actual {graph_total}",
                    )
                follower_values = graph_values(actual["charts"]["followers"])
                self.assertTrue(follower_values)
                self.assertEqual(follower_values[-1], actual["followers"])

        with app_module.app.app_context():
            actual_all = analytics_for(self.biz_id, "all")
            self.assertEqual(actual_all["visitors"], 9)
            self.assertEqual(actual_all["returning"], 1)
            self.assertEqual(actual_all["qr_visitors"], 6)
            self.assertEqual(actual_all["qr_returning"], 1)
            self.assertEqual(actual_all["sim"], 2)
            profile_values = graph_values(actual_all["charts"]["views"])
            self.assertEqual(len(profile_values), 58)
            self.assertEqual(sum(profile_values), 10)

    def test_product_view_tenant_attribution_and_demo_exclusion(self):
        with app_module.app.app_context():
            actual = analytics_for(self.biz_id, "all")
            self.assertEqual(
                [(row["name"], row["n"]) for row in actual["top_products"]],
                [("Owned product", 3)],
            )
            other = analytics_for(self.other_biz_id, "all")
            self.assertEqual(other["views"], 1)
            self.assertEqual(other["enquiries"], 1)
            self.assertEqual(
                [(row["name"], row["n"]) for row in other["top_products"]],
                [],
            )

    def test_dashboard_filter_changes_summary_and_graph(self):
        client = app_module.app.test_client()
        with client.session_transaction() as session:
            session["uid"] = self.owner_id
        seven = client.get("/dash?range=7")
        thirty = client.get("/dash?range=30")
        self.assertEqual(seven.status_code, 200)
        self.assertEqual(thirty.status_code, 200)
        seven_html = seven.get_data(as_text=True)
        thirty_html = thirty.get_data(as_text=True)
        self.assertRegex(seven_html, r'<div class="kpi"><b>2</b><span>Profile views</span>')
        self.assertRegex(thirty_html, r'<div class="kpi"><b>4</b><span>Profile views</span>')
        self.assertIn('href="/dash?range=7#analytics" aria-current="true"', seven_html)
        self.assertIn('href="/dash?range=30#analytics" aria-current="true"', thirty_html)
        seven_chart = re.search(
            r'<svg class="chart"[^>]*aria-label="Profile views over time">(.*?)</svg>',
            seven_html,
        )
        thirty_chart = re.search(
            r'<svg class="chart"[^>]*aria-label="Profile views over time">(.*?)</svg>',
            thirty_html,
        )
        self.assertIsNotNone(seven_chart)
        self.assertIsNotNone(thirty_chart)
        self.assertEqual(sum(graph_values(seven_chart.group(1))), 2)
        self.assertEqual(sum(graph_values(thirty_chart.group(1))), 4)

    def test_empty_data_and_null_enquiry_fields_render_safely(self):
        with app_module.app.app_context():
            empty = analytics_for(self.empty_biz_id, "all")
            self.assertEqual(empty["views"], 0)
            self.assertEqual(empty["qr"], 0)
            self.assertEqual(empty["enquiries"], 0)
            self.assertIn("No data yet", str(empty["charts"]["views"]))
            self.assertIn("No data yet", str(empty["charts"]["qr"]))
            self.assertIn("No data yet", str(empty["charts"]["enq"]))
            actual = analytics_for(self.biz_id, "all")
            self.assertIn("Enquiry from visitor", [item[1] for item in actual["recent"]])

    def test_secret_key_environment_override_and_local_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(app_module, "BASE", directory):
                with mock.patch.dict(os.environ, {"SECRET_KEY": "configured-test-key"}):
                    self.assertEqual(app_module._secret(), "configured-test-key")
                with mock.patch.dict(os.environ, {}, clear=True):
                    first = app_module._secret()
                    self.assertEqual(len(first), 64)
                    self.assertEqual(app_module._secret(), first)
                    self.assertEqual(
                        (Path(directory) / ".secret_key").read_text(encoding="ascii"),
                        first,
                    )


if __name__ == "__main__":
    unittest.main()
