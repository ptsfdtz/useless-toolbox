"""Run from the repository root with python -m unittest discover -s tests."""
import base64
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import openpyxl
from pypdf import PdfReader
from PyQt5.QtCore import QEvent
from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtTest import QTest

from app import TOOLS, ToolBox
from classification import PhotoOrganizer
from eveToPdf import convert_documents
from fileops import save_new
from jpgToPdf import image_pdf
from organizer import organize
from roster import Attendance, addresses, roster
from sendMessage import EmailSenderApp, send_batch

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
    "AScY42YAAAAASUVORK5CYII="
)


class TemporaryData(unittest.TestCase):
    def setUp(self):
        stage = tempfile.TemporaryDirectory()
        self.addCleanup(stage.cleanup)
        base = Path(stage.name)
        self.src, self.out = base / "输入", base / "输出"
        self.src.mkdir()
        self.out.mkdir()

    def workbook(self, *rows):
        path = self.src / "活动.xlsx"
        with closing(openpyxl.Workbook()) as book:
            for row in rows:
                book.active.append(row)
            book.save(path)
        return path


class FileTests(TemporaryData):
    def test_reject_overlap_in_both_directions_and_missing_choices(self):
        for a, b in [(self.src, self.src), (self.src, self.src.parent),
                     (self.src.parent, self.src), ("", self.out), (self.src, "")]:
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                organize(a, b)
        self.assertEqual(list(self.out.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "Windows extended paths")
    def test_extended_and_regular_paths_cannot_overlap(self):
        alias = Path("\\\\?\\" + str(self.src))
        (self.src / "sub").mkdir()
        (self.src / "a.jpg").write_bytes(b"original")
        for a, b in [(self.src, alias), (self.src, alias / "sub"), (alias / "sub", self.src)]:
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                organize(a, b)
        self.assertFalse((self.src / "JPEG").exists())

    @unittest.skipUnless(os.name == "nt", "Windows extended paths")
    def test_dated_subfolder_can_push_destination_past_max_path(self):
        name = "a" * (252 - len(str(self.src))) + ".jpg"
        photo = self.src / name
        photo.write_bytes(b"original")
        target = Path("\\\\?\\" + str(self.out)) / "JPEG/2025-01-01" / name
        self.addCleanup(target.unlink, missing_ok=True)
        with patch("organizer.taken_date", return_value="2025-01-01"):
            self.assertEqual(organize(self.src, self.out).copied, 1)
            self.assertEqual(organize(self.src, self.out).duplicates, 1)
        self.assertEqual(target.read_bytes(), photo.read_bytes())

    def test_output_replaced_during_copy_does_not_create_folders_in_source(self):
        for name in ("a.jpg", "b.jpg"):
            (self.src / name).write_bytes(b"original")

        def swap(progress):
            if progress != 50:
                return
            self.out.rename(self.out.with_name("original-output"))
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(self.src), str(self.out))
            else:
                self.out.symlink_to(self.src, target_is_directory=True)

        with patch("organizer.taken_date", return_value="2025-01-01"):
            result = organize(self.src, self.out, swap)
        self.assertEqual((result.copied, len(result.errors)), (1, 1))
        self.assertEqual(sorted(p.name for p in self.src.iterdir()), ["a.jpg", "b.jpg"])

    def test_numbered_copy_is_found_after_a_gap(self):
        (self.src / "a.jpg").write_bytes(b"copy")
        target = self.out / "JPEG/2025-01-01"
        target.mkdir(parents=True)
        (target / "a.jpg").write_bytes(b"keep")
        (target / "a (3).jpg").write_bytes(b"copy")
        with patch("organizer.taken_date", return_value="2025-01-01"), \
                patch("organizer.shutil.copy2", side_effect=AssertionError("duplicate write")):
            result = organize(self.src, self.out)
        self.assertEqual((result.copied, result.duplicates), (0, 1))
        self.assertEqual((target / "a.jpg").read_bytes(), b"keep")
        self.assertFalse((target / "a (2).jpg").exists())

    def test_free_original_name_takes_priority_over_similar_filenames(self):
        (self.src / "a.jpg").write_bytes(b"same")
        target = self.out / "JPEG/2025-01-01"
        target.mkdir(parents=True)
        (target / "a (2).jpg").write_bytes(b"same")
        with patch("organizer.taken_date", return_value="2025-01-01"):
            self.assertEqual(organize(self.src, self.out).copied, 1)
        self.assertEqual((target / "a.jpg").read_bytes(), b"same")
        self.assertEqual((target / "a (2).jpg").read_bytes(), b"same")

    def test_concurrent_same_content_is_not_duplicated(self):
        import fileops
        publish = fileops._publish

        def competing_writer(tmp, target):
            if target.name == "a.jpg":
                target.write_bytes(b"same")
            publish(tmp, target)

        with patch("fileops._publish", side_effect=competing_writer):
            result = save_new(self.out / "a.jpg", lambda tmp: tmp.write_bytes(b"same"),
                              deduplicate=True)
        self.assertEqual(result, (self.out / "a.jpg", False))
        self.assertEqual(list(self.out.iterdir()), [self.out / "a.jpg"])

    def test_corrupted_copy_with_equal_length_is_never_published(self):
        photo = self.src / "a.jpg"
        photo.write_bytes(b"good")
        with patch("organizer.taken_date", return_value="2025-01-01"), \
                patch("organizer.shutil.copy2", side_effect=lambda _, tmp: tmp.write_bytes(b"oops")):
            result = organize(self.src, self.out)
        self.assertEqual((result.copied, len(result.errors)), (0, 1))
        self.assertEqual(photo.read_bytes(), b"good")
        self.assertFalse(list(self.out.rglob("*.jpg")))
        self.assertFalse(list(self.out.rglob(".toolbox-*")))

    def test_copies_without_deleting_overwriting_or_recopying(self):
        (self.src / "sub").mkdir()
        photos = {"a.JPG": b"first", "sub/a.JPG": b"second", "file.jpeg": b"third",
                  "sub/raw.NEF": b"fourth", "keep.doc": b"original"}
        for name, data in photos.items():
            (self.src / name).write_bytes(data)
        old = self.out / "JPEG" / "2025-01-01" / "a.JPG"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"untouched")
        with patch("organizer.taken_date", return_value="2025-01-01"):
            result = organize(self.src, self.out)
            again = organize(self.src, self.out)
        self.assertEqual((result.copied, result.skipped, again.duplicates), (4, 1, 4))
        self.assertEqual(old.read_bytes(), b"untouched")
        self.assertEqual((old.parent / "a (2).JPG").read_bytes(), b"first")
        self.assertEqual((old.parent / "a (3).JPG").read_bytes(), b"second")
        self.assertEqual((self.out / "raw/2025-01-01/raw.NEF").read_bytes(), b"fourth")
        self.assertEqual({k: (self.src / k).read_bytes() for k in photos}, photos)

    def test_malformed_or_missing_exif(self):
        (self.src / "no.jpg").write_bytes(b"invalid file")
        self.assertEqual(organize(self.src, self.out).copied, 1)
        self.assertEqual((self.out / "JPEG/未注明日期/no.jpg").read_bytes(), b"invalid file")

    def test_renamed_photo_folders_do_not_redirect_a_running_batch(self):
        for side in ("input", "output"):
            with self.subTest(side=side):
                src, dest = self.src / side, self.out / side
                src.mkdir()
                dest.mkdir()
                for name in ("a.jpg", "b.jpg"):
                    (src / name).write_bytes(b"original")

                def replace(progress):
                    if progress == 50:
                        selected = src if side == "input" else dest
                        selected.rename(selected.with_name(side + "-old"))
                        selected.mkdir()
                        (selected / "b.jpg").write_bytes(b"unrelated")

                with patch("organizer.taken_date", return_value="2025-01-01"):
                    result = organize(src, dest, replace)
                self.assertEqual((result.copied, len(result.errors)), (1, 1))
                self.assertFalse((dest / "JPEG/2025-01-01/b.jpg").exists())

    def test_read_error_and_empty_input_report_progress(self):
        progress = []
        self.assertEqual(organize(self.src, self.out, progress.append).copied, 0)
        self.assertEqual(progress, [100])
        photo = self.src / "broken.arw"
        photo.write_bytes(b"file")
        with patch("organizer.taken_date", side_effect=OSError("bad")):
            self.assertEqual(len(organize(self.src, self.out).errors), 1)
        self.assertTrue(photo.is_file())

    def test_failed_copy_and_changed_source(self):
        photo = self.src / "a.jpeg"
        photo.write_bytes(b"first")

        def change(a, b):
            b.write_bytes(a.read_bytes())
            a.write_bytes(b"changed")

        with patch("organizer.taken_date", return_value="2025-01-01"), \
                patch("organizer.shutil.copy2", side_effect=change):
            self.assertEqual(len(organize(self.src, self.out).errors), 1)
        self.assertEqual(photo.read_bytes(), b"changed")
        self.assertFalse(list(self.out.rglob("*.jpeg")))
        self.assertFalse(list(self.out.rglob(".toolbox-*")))

    def test_existing_output_link_is_not_followed(self):
        real = self.out / "unrelated"
        real.mkdir()
        link = self.out / "JPEG"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(real), str(link))
        else:
            link.symlink_to(real, target_is_directory=True)
        (self.src / "photo.jpg").write_bytes(b"sample")
        with patch("organizer.taken_date", return_value="2025-01-01"):
            self.assertEqual(len(organize(self.src, self.out).errors), 1)
        self.assertFalse(list(real.iterdir()))

    def test_partial_file_not_published(self):
        def fail(tmp):
            tmp.write_bytes(b"incomplete")
            raise OSError("No space")
        with self.assertRaises(OSError):
            save_new(self.out / "output.pdf", fail)
        self.assertFalse(list(self.out.iterdir()))

    def test_cleanup_never_deletes_another_directory_at_the_same_path(self):
        def replace(tmp):
            tmp.write_bytes(b"our own staging file")
            self.out.rename(self.out.with_name("detached"))
            tmp.parent.mkdir(parents=True)
            (tmp.parent / "unrelated.txt").write_bytes(b"keep")
            tmp.write_bytes(b"somebody else's file")

        with self.assertRaises(ValueError):
            save_new(self.out / "output.pdf", replace)
        self.assertFalse((self.out / "output.pdf").exists())
        other = next(self.out.glob(".toolbox-*"))
        self.assertEqual((other / "unrelated.txt").read_bytes(), b"keep")
        self.assertEqual((other / "ready.pdf").read_bytes(), b"somebody else's file")

    def test_image_pdf_preserves_prior_output(self):
        old = self.out / "output.pdf"
        old.write_bytes(b"untouched")
        (self.src / "1.PNG").write_bytes(PNG)
        (self.src / "2.png").write_bytes(PNG)
        new = image_pdf(self.src, self.out)
        self.assertEqual(len(PdfReader(str(new)).pages), 2)
        self.assertNotEqual(new, old)
        self.assertEqual(old.read_bytes(), b"untouched")
        (self.src / "bad.JPG").write_bytes(b"bad")
        with self.assertRaises(OSError):
            image_pdf(self.src, self.out)
        self.assertEqual(len(list(self.out.iterdir())), 2)

    def test_image_pdf_rejects_file_replacement_between_pages(self):
        for name in ("a.png", "b.png"):
            (self.src / name).write_bytes(PNG)
        previous = self.out / "output.pdf"
        previous.write_bytes(b"prior")

        def replace(progress):
            if progress == 50:
                (self.src / "b.png").rename(self.src / "old.png")
                (self.src / "b.png").write_bytes(PNG)

        with self.assertRaises(ValueError):
            image_pdf(self.src, self.out, replace)
        self.assertEqual(list(self.out.iterdir()), [previous])
        self.assertEqual(previous.read_bytes(), b"prior")

    def test_document_batch_does_not_follow_replaced_destination(self):
        self.workbook(["one"]).rename(self.src / "a.xlsx")
        self.workbook(["two"]).rename(self.src / "b.xlsx")
        old = self.out.with_name("original-output")

        def replace(progress):
            if progress == 50:
                self.out.rename(old)
                if os.name == "nt":
                    import _winapi
                    _winapi.CreateJunction(str(self.src), str(self.out))
                else:
                    self.out.symlink_to(self.src, target_is_directory=True)

        self.assertIn("失败 1", convert_documents(self.src, self.out, replace))
        self.assertTrue((old / "a.pdf").is_file())
        self.assertFalse(list(self.src.glob("*.pdf")))
        self.assertFalse(list(self.src.glob(".toolbox-*")))

    @unittest.skipUnless(os.name == "nt", "Windows extended paths")
    def test_pdf_staging_handles_long_input_and_output_paths(self):
        dest = self.out / ("d" * (236 - len(str(self.out))))
        dest.mkdir()
        photo = Path("\\\\?\\" + str(dest)) / ("x" * 38 + ".png")
        photo.write_bytes(PNG)
        self.addCleanup(photo.unlink, missing_ok=True)
        self.workbook(["data"])
        self.assertIn("失败 0", convert_documents(self.src, dest))
        result = image_pdf(dest, dest)
        self.assertEqual(len(PdfReader(str(result)).pages), 1)
        self.assertEqual(len(list(dest.glob("*.pdf"))), 2)
        self.assertFalse(list(dest.glob(".toolbox-*")))

    @unittest.skipUnless(sys.platform == "win32", "Windows Word integration")
    def test_uppercase_docx_keeps_the_original_path(self):
        source = self.src / "Example.DOCX"
        source.write_bytes(b"placeholder")

        def export(paths, keep_active):
            self.assertFalse(paths["batch"])
            self.assertTrue(keep_active)
            self.assertEqual(Path(paths["input"]).name, source.name)
            Path(paths["output"]).write_bytes(b"%PDF-synthetic")

        with patch.dict(sys.modules, {"pythoncom": Mock()}), patch("docx2pdf.windows", side_effect=export):
            self.assertIn("失败 0", convert_documents(self.src, self.out))
        self.assertEqual(source.read_bytes(), b"placeholder")
        self.assertEqual((self.out / "Example.pdf").read_bytes(), b"%PDF-synthetic")

    def test_excel_generates_valid_paginated_pdf_without_clobbering(self):
        path = self.workbook(["姓名", "邮箱"], ["小王", "w@example.com"], ["some"] * 8,
                             ["x" * 2000], *[[i] for i in range(50)])
        before = path.read_bytes()
        old = self.out / "活动.pdf"
        old.write_bytes(b"existing")
        (self.src / "bad.xlsx").write_bytes(b"bad")
        (self.src / "sample.docx").write_bytes(b"example")
        with patch("eveToPdf.word_pdf", side_effect=OSError("no Word")):
            self.assertIn("失败 2", convert_documents(self.src, self.out))
        pdf = PdfReader(str(self.out / "活动 (2).pdf"))
        self.assertGreater(len(pdf.pages), 2)
        self.assertIn("小王", pdf.pages[0].extract_text())
        self.assertEqual(old.read_bytes(), b"existing")
        self.assertEqual(path.read_bytes(), before)


class RosterTests(TemporaryData):
    def test_attendance_saves_only_to_its_own_copy(self):
        path = self.workbook(["编号", "姓名", "班级"], [1, "甲", "任务一"], [2, "乙", "任务二"])
        before = path.read_bytes()
        prior = self.src / "活动-签到.xlsx"
        prior.write_bytes(b"existing")
        session = Attendance(path)
        session.sign(" 甲 ")
        self.assertIn("无需重复", session.sign("甲"))
        session.sign("乙")
        self.assertNotEqual(session.output, prior)
        self.assertEqual(prior.read_bytes(), b"existing")
        self.assertEqual(path.read_bytes(), before)
        with closing(openpyxl.load_workbook(session.output)) as book:
            self.assertEqual(book.active["C2"].value, "任务一")
            self.assertEqual(book.active["D2"].value, "已签到")
            self.assertEqual(book.active["D3"].value, "已签到")
        session.output.write_bytes(b"changed externally")
        with self.assertRaises(ValueError):
            session.sign("乙")
        self.assertEqual(session.output.read_bytes(), b"changed externally")

    def test_ambiguous_attendance_is_rejected(self):
        session = Attendance(self.workbook(["姓名"], ["甲"], ["甲"]))
        for name in ["甲", "", "丙"]:
            with self.assertRaises(ValueError):
                session.sign(name)
        self.assertIsNone(session.output)

    def test_recipient_addresses_not_keyed_by_name(self):
        path = self.workbook(["邮箱", "姓名"], ["a@example.com", "甲"], ["b@example.com", "甲"])
        self.assertEqual(addresses(path), [("甲", "a@example.com"), ("甲", "b@example.com")])
        self.assertEqual(roster(path, ["姓名"]), [(2, ("甲",)), (3, ("甲",))])

    def test_invalid_rows_fail_before_sending(self):
        for rows in [[["姓名"]], [["姓名", "邮箱"]], [["姓名", "邮箱"], ["甲", "invalid"]],
                     [["姓名", "邮箱"], ["甲", "a@example.com"], ["乙", "A@example.com"]],
                     [["姓名", "邮箱"], ["甲", "a@example.com\nBcc:x@example.com"]]]:
            with self.assertRaises(ValueError):
                addresses(self.workbook(*rows))

    @patch("sendMessage.smtplib.SMTP_SSL")
    def test_mock_smtp_failure_stops_without_silent_retry(self, smtp):
        server = smtp.return_value.__enter__.return_value
        server.send_message.side_effect = [{}, OSError("no connection")]
        progress = []
        result = send_batch("example@qq.com", "test", [("甲", "a@example.com"), ("乙", "b@example.com")],
                            "测试", "您好，{姓名}", progress.append)
        self.assertIn("1 / 2", result)
        self.assertEqual(progress, [50])
        self.assertEqual(server.send_message.call_count, 2)
        self.assertIn("甲", server.send_message.call_args_list[0].args[0].get_content())


class WindowTests(TemporaryData):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_all_six_windows_open_and_close(self):
        box = ToolBox()
        for _, cls in TOOLS:
            box.open_tool(cls)
            box.open_tool(cls)
            self.assertEqual(len(box.windows), 1)
            box.windows[cls].close()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
            self.assertEqual(box.windows, {})
        box.close()

    def test_background_task_completes_on_gui_thread(self):
        window = PhotoOrganizer()
        window.source.setText(str(self.src))
        window.destination.setText(str(self.out))
        window.start_button.click()
        self.assertFalse(window.start_button.isEnabled())
        self.assertFalse(window.close())
        for _ in range(200):
            if not window.worker:
                break
            QTest.qWait(10)
        self.assertIsNone(window.worker)
        self.assertIn("原件保留", window.message.text())
        self.assertTrue(window.start_button.isEnabled())
        self.assertTrue(window.close())

    @patch("sendMessage.smtplib.SMTP_SSL")
    def test_cancel_does_not_open_a_connection(self, smtp):
        form = EmailSenderApp()
        form.sender.setText("example@qq.com")
        form.password.setText("test")
        form.subject.setText("测试")
        form.body.setPlainText("您好")
        form.path.setText(str(self.workbook(["姓名", "邮箱"], ["甲", "a@example.com"])))
        with patch.object(QMessageBox, "exec_", return_value=QMessageBox.Cancel) as confirm:
            form.review()
            confirm.assert_called_once()
        smtp.assert_not_called()
        form.close()


if __name__ == "__main__":
    unittest.main()
