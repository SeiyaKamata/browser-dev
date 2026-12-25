"""生成済みの成果物の HTML が参照する URL。移動すると、過去の成果物が壊れる。"""
import os
import shutil
import tempfile
import unittest

from test_server import TOKEN, SERVER, Server, make_root

PUBLIC = ["comments.js", "ui/main.js", "ui/kit.css", "ui/neo/neo.css", "ui/neo/timeline.css", "ui/timeline/main.js", "ui/timeline/timeline.css",
          "assets/highlight.min.js", "assets/doc.css", "{work}/work-index-timeline.html", "{work}/index-timeline.html"]


class PublicUrls(unittest.TestCase):
    def test_artifact_port_serves_the_urls_old_html_refers_to(self):
        tmp = tempfile.mkdtemp(prefix="urls-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        token = os.path.join(tmp, "token")
        fd = os.open(token, os.O_WRONLY | os.O_CREAT, 0o600)
        os.write(fd, TOKEN.encode())
        os.close(fd)
        root, work = make_root(tmp)
        shutil.copy(os.path.join(SERVER, "web", "comments.js"), os.path.join(tmp, "shared", "comments.js"))
        srv = Server(root, 18830, token, os.path.join(tmp, "audit.log"))
        self.addCleanup(srv.stop)
        for path in PUBLIC:
            with self.subTest(path=path):
                self.assertEqual(srv.req("GET", "/_work/" + path.format(work=work), host="artifacts")[0], 200)


if __name__ == "__main__":
    unittest.main()
