import json
import unittest
from decimal import Decimal
from unittest.mock import patch

from . import model_router as router
from .model_router import Route, difficulty, eligible, load_routes

SMALL = Route("small", "s", tier=1)
LARGE = Route("large", "l", tier=3)
PAID = Route("paid", "p", tier=2, input_cost=Decimal("0.15"), output_cost=Decimal("0.60"))


class RoutingTests(unittest.TestCase):
    def test_difficulty(self):
        self.assertEqual(difficulty("What is SKU-42?", 1), 1)
        self.assertEqual(difficulty("When is delivery? What does it cost?", 2), 2)
        self.assertEqual(difficulty("Compare the pump and the valve", 6), 3)

    def test_cheapest_capable_route_is_first(self):
        self.assertEqual([r.name for r in eligible([LARGE, SMALL], 1)], ["small", "large"])
        self.assertEqual([r.name for r in eligible([SMALL, LARGE], 3)], ["large", "small"])

    def test_free_capable_route_beats_paid_route(self):
        self.assertEqual([r.name for r in eligible([PAID, LARGE], 2)], ["large", "paid"])

    def test_cost_rounds_up_to_a_micro_dollar(self):
        self.assertEqual(PAID.cost(1000, 100), 210)
        self.assertEqual(PAID.cost(1, 0), 1)
        self.assertEqual(SMALL.cost(10**6, 10**6), 0)

    def test_default_configuration_is_one_free_local_model(self):
        with patch.dict("os.environ", {"RAG_MODEL_ROUTES": "", "OLLAMA_CHAT_MODEL": "llama3.2"}):
            routes = load_routes()
        self.assertEqual([(r.model, r.cost(10**6, 10**6)) for r in routes], [("llama3.2", 0)])

    def test_configuration(self):
        text = json.dumps([dict(name="a", model="m", tier=2, input_cost="0.5")])
        with patch.dict("os.environ", RAG_MODEL_ROUTES=text):
            self.assertEqual(load_routes()[0].input_cost, Decimal("0.5"))

    def test_invalid_configuration_is_rejected(self):
        for value in ("{", "[]", '[{"name":"a"}]', '[{"name":"a","model":"m","tier":9}]',
                      '[{"name":"a","model":"m","tier":1,"input_cost":"-1"}]',
                      '[{"name":"a","model":"m","tier":1,"input_cost":"NaN"}]',
                      '[{"name":"a","model":"m","tier":1,"url":"http://x"}]',
                      '[{"name":"a","model":"m","tier":1,"endpoint":"cloud"}]',
                      '[{"name":"a","model":"m","tier":1,"endpoint":"other"}]',
                      '[{"name":"a","model":"m","tier":1},{"name":"a","model":"n","tier":1}]'):
            with patch.dict("os.environ", RAG_MODEL_ROUTES=value), self.assertRaises(ValueError, msg=value):
                load_routes()


class ProviderTests(unittest.TestCase):
    CLOUD = Route("gpu", "big", tier=3, input_cost=Decimal(1), endpoint="cloud")

    def test_cloud_route_is_unavailable_until_configured(self):
        with patch.dict("os.environ", RAG_CLOUD_OLLAMA_URL=""), patch("requests.post") as post:
            with self.assertRaises(TimeoutError):
                router.ollama_provider(self.CLOUD)("hello", 5)
        post.assert_not_called()

    def test_each_endpoint_uses_its_own_address(self):
        with patch.dict("os.environ", RAG_CLOUD_OLLAMA_URL="https://gpu.example", OLLAMA_BASE_URL="http://local:1"), \
                patch("requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = dict(response="ok", prompt_eval_count=1, eval_count=1)
            for route, url in ((self.CLOUD, "https://gpu.example/api/generate"), (SMALL, "http://local:1/api/generate")):
                self.assertEqual(router.ollama_provider(route)("hello", 5), ("ok", 1, 1))
                self.assertEqual(post.call_args.args[0], url)
                self.assertEqual(post.call_args.kwargs["json"]["options"], {"num_predict": 5, "num_ctx": 8192})
