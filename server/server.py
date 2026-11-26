#TODO: replace os.system. with subprocess.?

import os, sys
import time as t
import traceback
from multiprocessing import Process
from urllib import parse, request
from datetime import datetime

import pyautogui as pag
import cv2
import subprocess
import playsound3
import pyperclip
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QMovie
from PySide6.QtWidgets import QApplication, QMainWindow, QLabel, QMessageBox

def inpath(filename): return os.path.join("in", filename)
def outpath(filename): return os.path.join("out", filename)

SS_FILENAME = "screenshot.png"
CAM_FILENAME = "camera.png"

'''
AVAILABLE COMMANDS:
start 
command
screenshot
camera, closecam 
write
paste
play
setvol
show
msg
<builtin> exec

kill
'''

def start(process):
    subprocess.Popen(process)

def command(cmd):
    if os.system(cmd):
        print('command failed')

def screenshot(_):
    pag.screenshot(outpath(SS_FILENAME))

cam = None
def camera(_):
    global cam
    if cam is None or not cam.isOpened():
        cam = cv2.VideoCapture(0)
    ret, frame = cam.read()
    if ret:        
        cv2.imwrite(outpath(CAM_FILENAME), frame)      
    else:
        print("failed to capture image")

def closecam(_):
    if cam is not None and cam.isOpened():
        cam.release()

def write(string):
    pag.write(string, interval=0.02)

def paste(text):
    pyperclip.copy(text)
    pag.hotkey("ctrl", "v")

def play(music):
    playsound3.playsound(music, False)

def setvol(volume):
    subprocess.Popen("nircmdc mutesysvolume 0".split(), creationflags = subprocess.CREATE_NO_WINDOW)
    subprocess.Popen(f"nircmdc setsysvolume {volume}".split(), creationflags = subprocess.CREATE_NO_WINDOW)

def show_image(path, loops):
    #TODO: some polish (a lot actually)
    # transparency should be optional, and automatically time out the window
    # otherwise the window can stay (would be nice to disable minimising)
    #let's pray that i still understand this code tmrw
    #movie.setLoopCount

    app = QApplication([])
    window = QMainWindow(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    window.setWindowTitle(" ")
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    label = QLabel(window)
    label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    movie = QMovie(path)
    label.setMovie(movie)
    print(movie.loopCount())
    movie.start()
    size = movie.currentImage().size()

    label.setGeometry(0, 0, size.width(), size.height())
    window.setCentralWidget(label)
    window.setFixedSize(size.width(), size.height())

    window.show()
    app.exec()

downloaded = {}
def show(image: str):
    image, loops = image.split("\n")
    if image.startswith(("http://", "https://")):
        if image not in downloaded:
            ext = os.path.splitext(parse.urlsplit(image).path)[-1]
            path = inpath(f"{int(t.time() * 1000)}{ext}")

            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64)"}
            rq = request.Request(image, headers=headers)
            with request.urlopen(rq) as response, open(path, "wb") as f:
                f.write(response.read())
            downloaded[image] = path
        image = downloaded[image]
    proc = Process(target=show_image, args=(image, int(loops)))
    proc.start()

def message(prompt, type_):
    app = QApplication([])
    title = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    match type_:
        case "crit": QMessageBox.critical(None, title, prompt)
        case "warn": QMessageBox.warning(None, title, prompt)
        case "info": QMessageBox.information(None, title, prompt)
        case "ask": QMessageBox.question(None, title, prompt)

def msg(prompt):
    prompt, type_ = prompt.rsplit("\n", 1)
    proc = Process(target=message, args=(prompt, type_))
    proc.start()

def kill(_):
    global killed
    killed = True

def main():
    program_id=""
    if len(sys.argv) > 1:
        program_id = sys.argv[1]
    LOG_FILENAME = f"{program_id}-server.log"

    os.chdir(os.path.dirname(sys.argv[0]))
    log = open(outpath(LOG_FILENAME), "w", buffering=1, encoding="utf-8")
    sys.stdout = log
    sys.stderr = log
    print(f'server.py (id="{program_id}") running at {os.getcwd()}')

    if os.path.exists(outpath(SS_FILENAME)):
        os.remove(outpath(SS_FILENAME))
    if os.path.exists(outpath(CAM_FILENAME)):
        os.remove(outpath(CAM_FILENAME))

    killed = False
    while True:
        for file in sorted(os.listdir("in")):
            name, ext = os.path.splitext(file)
            if ext != ".sshrun": continue

            path = inpath(file)
            try: ident, timestamp, option = name.split("-")
            except ValueError:
                os.remove(path)
                continue
            if ident != program_id: continue

            t.sleep(0.1)
            with open(path, encoding="utf-8") as f:
                try:
                    func = eval(option)
                    arg = f.read()
                    print(f'executing {option}("{arg}")')
                    func(arg)
                except Exception:
                    traceback.print_exc()
                finally: log.flush()
            os.remove(path)

            if killed:
                print(f'server (id="{program_id}") shutting down')
                log.flush()
                log.close()
                #os.remove(outpath(LOG_FILENAME))
                closecam(...)
                sys.exit(0)
        t.sleep(0.1)

if __name__ == "__main__":
    main()