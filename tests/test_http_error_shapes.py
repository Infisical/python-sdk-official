"""HTTP failures must retain the SDK exception contract for any JSON shape."""
import json
import unittest
from unittest import mock

import requests

from infisical_sdk.infisical_requests import APIError, InfisicalRequests


def response(body, status=503, raw=False):
    result = requests.Response()
    result.status_code = status
    result.url = "https://example.invalid/api/test"
    result._content = (body if raw else json.dumps(body)).encode("utf-8")
    result.encoding = "utf-8"
    result.headers["Content-Type"] = "application/json"
    return result


class HTTPErrorShapeTests(unittest.TestCase):
    def setUp(self):
        self.api = InfisicalRequests("https://example.invalid")
        self.addCleanup(self.api.session.close)

    def test_non_object_json_errors_preserve_status_and_body(self):
        for status in (400, 503):
            for payload in (None, [], ["unavailable"], "unavailable", 42, False):
                with self.subTest(status=status, payload=payload):
                    result = response(payload, status)
                    with self.assertRaises(APIError) as caught:
                        self.api._handle_response(result)
                    self.assertEqual(caught.exception.status_code, status)
                    self.assertEqual(caught.exception.response, {"message": result.text})
                    self.assertIn(result.text, str(caught.exception))

    def test_public_methods_raise_api_error_without_retrying_http_failures(self):
        methods = ("get", "post", "post_once", "patch", "put", "delete", "delete_once")
        for method in methods:
            for status in (400, 503):
                with self.subTest(method=method, status=status):
                    wire_method = method[:-5] if method.endswith("_once") else method
                    reply = response(None, status)
                    with mock.patch.object(
                        self.api.session, wire_method, return_value=reply
                    ) as send:
                        with mock.patch(
                            "infisical_sdk.infisical_requests.time.sleep"
                        ) as sleep:
                            with self.assertRaises(APIError) as caught:
                                getattr(self.api, method)(path="/api/test", model=dict)
                            self.assertEqual(caught.exception.status_code, status)
                            send.assert_called_once()
                            sleep.assert_not_called()

    def test_object_errors_keep_all_fields_and_existing_messages(self):
        for payload, message in (
            ({"message": "Denied", "reqId": "req-1"}, "Denied"),
            ({"error": "Unavailable"}, "Unknown error"),
            ({"message": [{"path": ["name"], "message": "Required"}]}, "Required"),
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(APIError) as caught:
                    self.api._handle_response(response(payload, 403))
                self.assertEqual(caught.exception.status_code, 403)
                self.assertEqual(caught.exception.response, payload)
                self.assertIn(message, str(caught.exception))

    def test_non_json_http_errors_keep_existing_raw_text_fallback(self):
        for body in ("<html>Unavailable</html>", "", '{"unfinished":'):
            with self.subTest(body=body):
                with self.assertRaises(APIError) as caught:
                    self.api._handle_response(response(body, raw=True))
                self.assertEqual(caught.exception.response, {"message": body})
                self.assertEqual(caught.exception.status_code, 503)

    def test_successful_json_shapes_are_unchanged(self):
        for payload in (None, [], ["ok"], "ok", 42, False, {"ok": True}):
            with self.subTest(payload=payload):
                self.assertEqual(self.api._handle_response(response(payload, 200)), payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
