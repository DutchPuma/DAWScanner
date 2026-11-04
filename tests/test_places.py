import os
import tempfile
import unittest

import places


class MountParsingTests(unittest.TestCase):
    def test_unescape_mount_paths(self):
        self.assertEqual(places._unescape(r"/mnt/FL\040Projects"), "/mnt/FL Projects")
        self.assertEqual(places._unescape(r"/mnt/a\134b"), "/mnt/a\\b")
        self.assertEqual(places._unescape("/mnt/gewoon"), "/mnt/gewoon")

    def test_parse_mounts(self):
        text = "\n".join(
            [
                "//nas.local/FL /mnt/FL\\040Projects cifs rw 0 0",
                "nas:/export /mnt/nfs nfs4 rw 0 0",
                "/dev/sda1 / ext4 rw 0 0",
                "kapot",
            ]
        )
        mounts = places.parse_mounts(text)
        self.assertEqual(len(mounts), 3)
        self.assertEqual(mounts[0]["path"], "/mnt/FL Projects")
        self.assertEqual(mounts[0]["source"], "//nas.local/FL")
        self.assertEqual(mounts[0]["fstype"], "cifs")

    def test_network_mounts_only_network_filesystems(self):
        mounts = [
            {"source": "//laptop2/FL", "path": "/mnt/laptop2", "fstype": "cifs"},
            {"source": "/dev/sda1", "path": "/", "fstype": "ext4"},
            {"source": "nas:/data", "path": "/mnt/data", "fstype": "nfs4"},
            {"source": "//laptop2/FL", "path": "/mnt/laptop2", "fstype": "cifs"},
        ]
        result = places.network_mounts(mounts)
        self.assertEqual([item["path"] for item in result], ["/mnt/data", "/mnt/laptop2"])
        self.assertEqual(result[1]["name"], "FL (laptop2)")
        self.assertTrue(all(item["network"] for item in result))

    def test_parse_gvfs_name(self):
        share = places.parse_gvfs_name("smb-share:server=nas.local,share=FL%20Projects")
        self.assertEqual(share["name"], "FL Projects (nas.local)")
        self.assertEqual(share["fstype"], "smb-share")
        self.assertTrue(share["network"])
        self.assertIsNone(places.parse_gvfs_name("mtp:host=telefoon"))
        self.assertIsNone(places.parse_gvfs_name("geen-share"))
        sftp = places.parse_gvfs_name("sftp:host=server,user=dylan")
        self.assertEqual(sftp["name"], "dylan@server")

    def test_gvfs_mount_uri(self):
        self.assertEqual(
            places.gvfs_mount_uri(
                "/run/user/1000/gvfs/smb-share:server=nas.local,share=FL%20Projects/Muziek"
            ),
            "smb://nas.local/FL Projects",
        )
        self.assertEqual(
            places.gvfs_mount_uri("/run/user/1000/gvfs/smb-share:server=nas.local,share=FL,user=puma"),
            "smb://puma@nas.local/FL",
        )
        self.assertEqual(
            places.gvfs_mount_uri("/run/user/1000/gvfs/sftp:host=server,user=dylan"),
            "sftp://dylan@server/",
        )
        self.assertIsNone(places.gvfs_mount_uri("/mnt/laptop2"))
        self.assertIsNone(places.gvfs_mount_uri("/run/user/1000/gvfs/mtp:host=telefoon"))

    def test_is_network_path(self):
        roots = ["/mnt/share", "/run/user/1000/gvfs/smb-share:x"]
        self.assertTrue(places.is_network_path("/mnt/share", roots))
        self.assertTrue(places.is_network_path("/mnt/share/FL Project", roots))
        self.assertTrue(places.is_network_path("/run/user/1000/gvfs/smb-share:x/Muziek", roots))
        self.assertFalse(places.is_network_path("/mnt/share-oud", roots))
        self.assertFalse(places.is_network_path("/home/dylan", roots))


class BrowseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "Techno"))
        os.makedirs(os.path.join(self.root, "ambient"))
        os.makedirs(os.path.join(self.root, ".verborgen"))
        with open(os.path.join(self.root, "nota.txt"), "w") as fh:
            fh.write("x")

    def test_lists_directories_sorted_and_skips_hidden_and_files(self):
        result = places.browse(self.root)
        self.assertEqual([entry["name"] for entry in result["entries"]], ["ambient", "Techno"])
        # browse() geeft het echte pad terug; op macOS is /var een symlink naar
        # /private/var, dus vergelijk ook met het echte pad.
        self.assertEqual(result["parent"], os.path.realpath(os.path.dirname(self.root)))
        self.assertIsNone(result["error"])
        self.assertFalse(result["truncated"])
        self.assertTrue(result["selectable"])
        self.assertEqual(result["path"], os.path.realpath(self.root))
        self.assertEqual(result["shortcuts"], places.shortcuts())
        for entry in result["entries"]:
            self.assertFalse(entry["network"])

    def test_truncates_long_lists(self):
        for index in range(5):
            os.makedirs(os.path.join(self.root, f"map{index}"))
        result = places.browse(self.root, limit=3)
        self.assertEqual(len(result["entries"]), 3)
        self.assertTrue(result["truncated"])

    def test_missing_directory_reports_error(self):
        missing = os.path.join(self.root, "bestaat-niet")
        result = places.browse(missing)
        self.assertEqual(result["entries"], [])
        self.assertIsNotNone(result["error"])
        self.assertFalse(result["selectable"])
        self.assertEqual(result["path"], os.path.realpath(missing))

    def test_file_is_not_browsable(self):
        with self.assertRaises(ValueError):
            places.browse(os.path.join(self.root, "nota.txt"))

    def test_empty_path_uses_home(self):
        result = places.browse("")
        self.assertEqual(result["path"], os.path.realpath(os.path.expanduser("~")))
        self.assertTrue(os.path.isdir(result["path"]))

    def test_root_has_no_parent(self):
        result = places.browse(os.sep)
        self.assertIsNone(result["parent"])


if __name__ == "__main__":
    unittest.main()
