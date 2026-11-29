"""Offline regression for read-only movie retrieval validation."""
import unittest
from unittest.mock import patch
from probe_movie_frames import metadata_size, paths, request_bytes

class MovieProbeTest(unittest.TestCase):
    def test_size(self):
        self.assertEqual(metadata_size({"leds_per_frame":210,"frames_number":100,"descriptor_type":"rgbw_raw"}),84000)
        for value in (0,True,100000000):
            with self.assertRaises(ValueError):
                metadata_size({"leds_per_frame":value,"frames_number":100,"descriptor_type":"rgbw_raw"})

    def test_current_only_with_verified_identity(self):
        movie={"id":3,"unique_id":"a"}
        self.assertEqual(len(list(paths(movie,{"id":3,"unique_id":"b"}))),3)
        self.assertIn("/xled/v1/led/movie/full",list(paths(movie,{"id":3,"unique_id":"a"})))
        with self.assertRaises(ValueError):
            list(paths({"id":"3"},{}))

    @patch("probe_movie_frames.http.client.HTTPConnection")
    def test_request_bytes_uses_http_connection(self, connection):
        conn = connection.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "application/octet-stream"
        response.read.return_value = b"abc"
        self.assertEqual(request_bytes("192.168.1.10", "/xled/v1/movies/1/full", token="test", limit=3),
                         (200, "application/octet-stream", b"abc"))
        connection.assert_called_once_with("192.168.1.10", timeout=5)
        conn.request.assert_called_once_with("GET", "/xled/v1/movies/1/full", body=None,
                                            headers={"Accept":"*/*","X-Auth-Token":"test"})
        conn.close.assert_called_once()
