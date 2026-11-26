import os, sys, ctypes, time as t
import paramiko

from PySide6.QtCore import QObject, Qt, QSize, QTimer, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QWidget,
    QLabel,
    QPushButton,
    QPlainTextEdit,
    QTextEdit,
    QLineEdit,
    QCheckBox,
    QSlider,
    QComboBox,
    QProgressBar)
from PySide6.QtGui import QCloseEvent, QPixmap, QResizeEvent, QIcon

DEBUG = False

SERVER_PATH = r"C:\Windows\Temp\server"
def server_path(relpath): return os.path.join(SERVER_PATH, relpath)
APP_ICON: QIcon

LOG_FILENAME = "server.log"
SS_FILENAME = "screenshot.png"
CAM_FILENAME = "camera.png"
def inpath(filename): return os.path.join("in", filename)
def outpath(filename): return os.path.join("out", filename)
def savepath(filename): return os.path.join("saved", filename)

def get_id(): return hex(round(t.time()*1000))[-8:].upper()
SERVER_ID = get_id()
LOG_FILENAME = f"{SERVER_ID}-{LOG_FILENAME}"

class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Login")
        self.setWindowIcon(APP_ICON)
        self.create_ui()

    def create_ui(self):
        Qbtn = (QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.button_box = QDialogButtonBox(Qbtn)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)

        layout = QGridLayout()

        self.inputs = "hostname user password".split()
        self.input_labels = ["Hostname:", "User:", "Password:"]
        self.text_inputs = []
        for i, text in enumerate(self.input_labels):
            label = QLabel(text)
            layout.addWidget(label, i, 0)

            text_input = QLineEdit()
            text_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self.text_inputs.append(text_input)
            layout.addWidget(text_input, i, 1)

        layout.addWidget(self.button_box, len(self.input_labels), 0, 1, 2)
        self.setLayout(layout)

    def accept(self):
        hostname, user, password = (text_input.text() for text_input in self.text_inputs)
        if not user: user = None
        self.credentials = (hostname, user, password)
        super().accept()

class SSHClient():
    def __init__(self, credentials):
        self.hostname, self.user, self.password = credentials
        if DEBUG:
            self.username = self.user or "DEBUG"
            return
        self.ssh_client = paramiko.SSHClient()
        self.ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy)
        self.ssh_client.connect(hostname=self.hostname, username=self.user, password=self.password, look_for_keys=False)
        self.sftp_client = self.ssh_client.open_sftp()
        self.username = self.ssh_client.get_transport().get_username() #type: ignore
    
    def close(self):
        if DEBUG: return
        self.sftp_client.close()
        self.ssh_client.close()

    def send_file(self, path, server_path):
        if DEBUG: return
        self.sftp_client.put(path, server_path)

    def get_file(self, server_path, path):
        if DEBUG: return
        self.sftp_client.get(server_path, path)

    def exists(self, server_path):
        if DEBUG: return False
        try:
            self.sftp_client.stat(server_path)
            return True
        except IOError:
            return False
        
    def mkdir(self, dir_path):
        if DEBUG: return
        try: self.sftp_client.mkdir(dir_path)
        except IOError: pass #to ignore folder already existing
    
    def send_dir(self, path, server_path):
        self.mkdir(server_path)
        for item in os.listdir(path):
            item_path = os.path.join(path, item)
            if os.path.isfile(item_path):
                self.send_file(item_path, os.path.join(server_path, item))
            else:
                self.send_dir(item_path, os.path.join(server_path, item))

class StartServerWorker(QThread):
    output = Signal(str)

    def __init__(self, ssh: SSHClient):
        super().__init__()
        self.ssh = ssh

    def exec_command(self, cmd):
        self.output.emit(cmd)
        if DEBUG: return ""

        stdin, stdout, stderr = self.ssh.ssh_client.exec_command(cmd)
        stdout.channel.set_combine_stderr(True)

        output = ""
        while not stdout.channel.exit_status_ready():
            try:
                line = stdout.readline()
                if not line: continue
                self.output.emit(line.rstrip())
                output += line
            except UnicodeDecodeError as e:
                self.output.emit(str(e))

        self.output.emit("Command exited with code"
                         f"{stdout.channel.recv_exit_status()}")
        t.sleep(1)
        return output

    def run(self):
        self.output.emit("Copying server files...")
        self.ssh.send_dir("server", SERVER_PATH)

        self.output.emit("Installing required modules...")
        self.exec_command("py -m pip install -r "
                          f"{server_path("requirements.txt")}")

        self.output.emit("Starting server...")
        batch_path = f"{server_path(SERVER_ID)}.bat"
        self.exec_command(f"echo start pyw {server_path("server.py")} {SERVER_ID} > {batch_path}")

        query = self.exec_command("query session")
        session = 0
        for line in query.split("\n"):
            match tuple(line.split()):
                case ["console", self.ssh.username, s, "Active"]:
                    session = s
        if session: self.output.emit(f"Found session id: {session}.")
        else: self.output.emit("No session found.")
        
        self.exec_command(f'"{server_path("psexec64")}" -i {session} '
                          f'-u "{self.ssh.username}" -p "{self.ssh.password}" '
                          f'-accepteula -nobanner "{batch_path}"') #TODO: consider -d
        self.exec_command(f"del {batch_path}")

        self.output.emit("Done.")
        self.finished.emit()

class StartServerDialog(QDialog):
    def __init__(self, ssh: SSHClient):
        super().__init__()
        self.ssh = ssh

        self.setWindowTitle("Starting server")

        self.output = QTextEdit()
        self.output.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.output.setReadOnly(True)

        self.button = QPushButton("Finish and open client")
        self.button.setDisabled(True)
        self.button.clicked.connect(self.accept)

        layout = QVBoxLayout()
        layout.addWidget(self.output)
        layout.addWidget(self.button)
        self.setLayout(layout)

        self.worker = StartServerWorker(self.ssh)
        self.worker.output.connect(self.output.append)
        self.worker.finished.connect(lambda: self.button.setDisabled(False))
        self.worker.start()

class ResizableImageLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(10, 10)
        self.original = QPixmap()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self.resize_image()
    
    def set_image(self, pixmap: QPixmap):
        self.original = pixmap
        self.resize_image()

    def resize_image(self):
        if self.original.isNull():
            self.clear()
            return
        self.setPixmap(self.original.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def save(self, path: str):
        return self.original.save(path)

class FlexibleButton(QPushButton):
    def __init__(self, text, parent=None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text())+16, super().minimumSizeHint().height())

#TODO-TEST: close connection on window close
#TODO: handle disconnects
#one TODO in update_ui
#ADDITIONAL FEATURES: fps slider
class MainWindow(QMainWindow):
    def __init__(self, ssh: SSHClient):
        super().__init__()
        self.ssh = ssh

        self.setWindowTitle("Troll SSH Client")
        self.create_ui()

        self.image_disabled_pixmap = QPixmap("img/disabled.png")
        self.no_image_pixmap = QPixmap("img/no-image.png")
        self.was_cam_enabled = True
        self.was_ss_enabled = True
        self.update_ui()

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_ui)
        self.timer.start(1000)

        self.progress_timer = QTimer()
        self.progress_timer.timeout.connect(self.update_progress)
        self.progress_timer.start(20)
    
    def closeEvent(self, event: QCloseEvent):
        try: self.send_command("kill")
        finally:
            self.ssh.close()
        event.accept()

    def create_ui(self):
        main_layout = QVBoxLayout()
        #----------
        image_layout = QHBoxLayout()

        self.screenshot = ResizableImageLabel()
        image_layout.addWidget(self.screenshot, 1)

        self.camera = ResizableImageLabel()
        image_layout.addWidget(self.camera, 1)

        main_layout.addLayout(image_layout, 1)
        #----------
        controls_layout = QHBoxLayout()

        left_controls_layout = QVBoxLayout()

        switch_layout = QHBoxLayout()
        self.ss_checkbox = QCheckBox("Screenshot")
        switch_layout.addWidget(self.ss_checkbox)

        self.ss_save_button = FlexibleButton("Save")
        self.ss_save_button.clicked.connect(lambda: self.save_image(
            self.screenshot,
            SS_FILENAME))
        self.ss_save_button.setEnabled(False)
        self.ss_checkbox.stateChanged.connect(self.ss_save_button.setEnabled)
        switch_layout.addWidget(self.ss_save_button)

        self.cam_checkbox = QCheckBox("Camera")
        switch_layout.addWidget(self.cam_checkbox)

        self.cam_save_button = FlexibleButton("Save")
        self.cam_save_button.clicked.connect(lambda: self.save_image(
            self.camera,
            CAM_FILENAME))
        self.cam_save_button.setEnabled(False)
        self.cam_checkbox.stateChanged.connect(self.cam_save_button.setEnabled)
        switch_layout.addWidget(self.cam_save_button)
        left_controls_layout.addLayout(switch_layout, 1)

        volume_layout = QHBoxLayout()
        self.vol_label = QLabel("0")
        volume_layout.addWidget(self.vol_label)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        #self.vol_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.vol_slider.setMinimum(0)
        self.vol_slider.setMaximum(100)
        self.vol_slider.valueChanged.connect(self.vol_label.setNum)
        volume_layout.addWidget(self.vol_slider, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.vol_set_button = FlexibleButton("Set volume")
        self.vol_set_button.clicked.connect(self.send_vol)
        volume_layout.addWidget(self.vol_set_button)

        self.vol_auto_checkbox = QCheckBox("Auto")
        self.vol_auto_checkbox.stateChanged.connect(self.vol_set_button.setDisabled)
        volume_layout.addWidget(self.vol_auto_checkbox)
        left_controls_layout.addLayout(volume_layout, 1)

        command_layout = QGridLayout()
        self.command_input = QLineEdit()
        #self.command_input.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        command_layout.addWidget(self.command_input, 0, 0, 1, 2)

        self.command_list = "start command play show".split()
        self.readable_command_list = ["Start program", "Execute command", "Play music", "Show image"]
        self.command_select = QComboBox()
        self.command_select.addItems(self.readable_command_list)
        command_layout.addWidget(self.command_select, 1, 0)

        self.command_run_button = FlexibleButton("Run")
        self.command_run_button.clicked.connect(self.send_cmd)
        self.command_input.returnPressed.connect(self.command_run_button.click)
        command_layout.addWidget(self.command_run_button, 1, 1)
        left_controls_layout.addLayout(command_layout)

        self.status_label = QLabel(f"Connected to {self.ssh.username}@{self.ssh.hostname}\n"
                                   f"server.py id=\"{SERVER_ID}\"",
                                   alignment=Qt.AlignmentFlag.AlignBottom,
                                   textInteractionFlags=Qt.TextInteractionFlag.TextSelectableByMouse)
        left_controls_layout.addWidget(self.status_label, 1)

        self.refresh_progress = QProgressBar(maximum=1000,
                                             textVisible=False,
                                             invertedAppearance=True)
        left_controls_layout.addWidget(self.refresh_progress)

        controls_layout.addLayout(left_controls_layout, 1)
        #-----
        text_input_layout = QGridLayout()

        self.text_input = QPlainTextEdit()
        self.text_input.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        text_input_layout.addWidget(self.text_input, 0, 0, 1, 2)

        self.text_cmd_list = "msg write exec paste".split()
        self.readable_text_cmd_list = ["Show message", "Send keypresses", "Execute code", "Paste text"]
        self.text_cmd_select = QComboBox()
        self.text_cmd_select.addItems(self.readable_text_cmd_list)
        text_input_layout.addWidget(self.text_cmd_select, 1, 0, 1, 2)

        self.message_list = "crit warn info ask".split()
        self.readable_message_list = ["Critical", "Warning", "Information", "Question"]
        self.message_select = QComboBox()
        self.message_select.addItems(self.readable_message_list)
        self.text_cmd_select.currentIndexChanged.connect(
            lambda idx: self.message_select.setEnabled(self.text_cmd_list[idx]=="msg"))
        text_input_layout.addWidget(self.message_select, 2, 0)

        self.text_cmd_run_button = FlexibleButton("Run")
        self.text_cmd_run_button.clicked.connect(self.send_text_cmd)
        text_input_layout.addWidget(self.text_cmd_run_button, 2, 1)

        controls_layout.addLayout(text_input_layout, 1)
        #-----
        self.text_output = QTextEdit(readOnly=True)
        
        controls_layout.addWidget(self.text_output, 1)

        main_layout.addLayout(controls_layout, 1)
        #----------
        widget = QWidget()
        widget.setLayout(main_layout)
        self.setCentralWidget(widget)

    def get_pixmap_from_server(self, filename):
        srvr_path = server_path(outpath(filename))
        if self.ssh.exists(srvr_path):
            path = inpath(filename)
            self.ssh.get_file(srvr_path, path)
            return QPixmap(path)
        return self.no_image_pixmap

    def update_ui(self):
        if self.ss_checkbox.isChecked():
            screenshot = self.get_pixmap_from_server(SS_FILENAME)
            self.screenshot.set_image(screenshot)
            self.send_command("screenshot")
            self.was_ss_enabled = True
        elif self.was_ss_enabled:
            self.screenshot.set_image(self.image_disabled_pixmap)
            self.was_ss_enabled = False
        
        if self.cam_checkbox.isChecked():
            camera = self.get_pixmap_from_server(CAM_FILENAME)
            self.camera.set_image(camera)
            self.send_command("camera")
            self.was_cam_enabled = True
        elif self.was_cam_enabled:
            self.camera.set_image(self.image_disabled_pixmap)
            self.was_cam_enabled = False
            self.send_command("closecam")

        if self.vol_auto_checkbox.isChecked():
            self.send_vol()
        
        srvr_path = server_path(outpath(LOG_FILENAME))
        if self.ssh.exists(srvr_path):
            path = inpath(LOG_FILENAME)
            self.ssh.get_file(srvr_path, path)
            with open(path, encoding="utf-8") as f:
                log = f.read()
            self.text_output.setText(log)
            scrollbar = self.text_output.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
            #TODO: auto-scroll to bottom/preserve position (tests needed)

    def update_progress(self):
        self.refresh_progress.setValue(self.timer.remainingTime())

    def save_image(self, image_label: ResizableImageLabel, name):
        path = savepath(f"{get_id()}-{name}")
        if not image_label.save(path):
            QMessageBox.warning(self, "Save failed", f"Could not save image:\n{path}")

    def send_command(self, cmd, contents=""):
        if DEBUG: print(cmd, contents)
        filename = f"{SERVER_ID}-{get_id()}-{cmd}.sshrun"
        path = outpath(filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        self.ssh.send_file(path, server_path(inpath(filename)))
        os.remove(path)

    def send_vol(self):
        volume = self.vol_slider.value()*65535//100
        self.send_command("setvol", str(volume))

    def send_cmd(self):
        cmd = self.command_list[self.command_select.currentIndex()]
        contents = self.command_input.text()
        if cmd == "show":
            loops = -1
            try: contents, loops = contents.split("|", 1)
            except ValueError: pass
            else:
                try: loops = int(loops)
                except ValueError:
                    QMessageBox.warning(self, "Invalid input",
                                        f'Given number of loops - "{loops}" is not an integer')
                    return
        self.command_input.clear()
        if cmd in ("play", "show"):
            contents = contents.rstrip(" ").strip('"')
            if os.path.isfile(contents):
                relpath = inpath(os.path.basename(contents))
                self.ssh.send_file(contents, server_path(relpath))
                contents = relpath
        if cmd == "play": self.send_vol()
        if cmd == "show": contents = f"{contents}\n{loops}" #type: ignore
        self.send_command(cmd, contents)

    def send_text_cmd(self):
        cmd = self.text_cmd_list[self.text_cmd_select.currentIndex()]
        contents = self.text_input.toPlainText()
        self.text_input.clear()
        if cmd == "msg":
            type_ = self.message_list[self.message_select.currentIndex()]
            contents = f"{contents}\n{type_}"
        self.send_command(cmd, contents)

def main():
    global DEBUG
    DEBUG = "--debug" in sys.argv
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"troll.ssh.client.{SERVER_ID.lower()}")

    app = QApplication(sys.argv)
    global APP_ICON
    APP_ICON = QIcon("img/icon.ico")
    app.setWindowIcon(APP_ICON)

    login_dlg = LoginDialog()
    if not login_dlg.exec(): return
    
    ssh = SSHClient(login_dlg.credentials)

    start_srv_dlg = StartServerDialog(ssh)
    if not start_srv_dlg.exec(): return
    
    window = MainWindow(ssh)
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    try: main()
    except Exception as e:
        QMessageBox.critical(None, "Error", f"An exception occured:\n{type(e).__name__}<{e}>")
        sys.exit(1)