import smtplib
import ssl
from email.message import EmailMessage

from PyQt5.QtWidgets import (
    QFileDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton
)

from roster import addresses, valid_address
from ui import TaskWindow, launch


def smtp_host(account):
    if not valid_address(account):
        raise ValueError("请输入有效的发件地址。")
    hosts = {"163.com": "smtp.163.com", "gmail.com": "smtp.gmail.com", "qq.com": "smtp.qq.com"}
    domain = account.split("@")[1].lower()
    if domain not in hosts:
        raise ValueError("目前仅支持 163、Gmail 和 QQ 邮箱。")
    return hosts[domain]


def send_batch(sender, password, recipients, subject, body, progress):
    host = smtp_host(sender)
    sent = 0
    try:
        with smtplib.SMTP_SSL(host, 465, timeout=25, context=ssl.create_default_context()) as smtp:
            smtp.login(sender, password)
            for name, address in recipients:
                msg = EmailMessage()
                msg["Subject"], msg["From"], msg["To"] = subject, sender, address
                msg.set_content(body.replace("{姓名}", name))
                if smtp.send_message(msg):
                    raise smtplib.SMTPRecipientsRefused({})
                sent += 1
                progress(sent * 100 // len(recipients))
    except Exception:
        return (f"发送中断，服务器已接受 {sent} / {len(recipients)} 封。"
                "请检查服务商设置和已发送记录，避免重复发送。")
    return f"服务器已接受 {sent} 封邮件。"


class EmailSenderApp(TaskWindow):
    def __init__(self):
        super().__init__("邮件发送", "核对名单和内容")
        self.sender = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.subject = QLineEdit()
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("可使用 {姓名} 代入收件人姓名")
        for label, field in [("发件邮箱", self.sender), ("邮箱授权码", self.password),
                             ("主题", self.subject), ("正文", self.body)]:
            self.fields.addWidget(QLabel(label))
            self.fields.addWidget(field)
        choose = QPushButton("选择 XLSX 名单（姓名、邮箱）")
        self.fields.addWidget(choose)
        self.fields.addWidget(self.path)
        choose.clicked.connect(self.choose)
        self.start_button.clicked.connect(self.review)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择名单", "", "名单 (*.xlsx)")
        if path:
            self.path.setText(path)

    def review(self):
        sender, password = self.sender.text().strip(), self.password.text()
        subject, body = self.subject.text().strip(), self.body.toPlainText().strip()
        try:
            smtp_host(sender)
            if not password or not subject or not body or not subject.isprintable():
                raise ValueError("请填写授权码、单行主题和正文。")
            recipients = addresses(self.path.text())
        except Exception as exc:
            self.message.setText(str(exc))
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("确认发送邮件")
        dialog.setIcon(QMessageBox.Question)
        dialog.setText(f"向 {len(recipients)} 个地址分别发送邮件？")
        dialog.setInformativeText("展开详细信息核对名单和首封预览。确认后无法撤回。")
        dialog.setDetailedText(f"发件人 · {sender}\n主题 · {subject}\n\n" +
                               body.replace("{姓名}", recipients[0][0]) + "\n\n" +
                               "\n".join(f"{name}  {addr}" for name, addr in recipients))
        dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        if dialog.exec_() != QMessageBox.Yes:
            return
        self.password.clear()
        self.start_task(lambda progress: send_batch(sender, password, recipients, subject, body, progress))


def main():
    return launch(EmailSenderApp)


if __name__ == "__main__":
    main()
