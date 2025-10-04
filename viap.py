#=============================================================================
# Project Name    : ビデオ画像分析プログラム
# File Name       : viap.py
# Encoding        : UTF-8
# Creation Date   : 2025.09.14  1.00 
# 
#   Copyright (c) 2025 合同会社真庭ネットエンジニアリング All rights reserved.
#   Released under the MIT license
#   https://opensource.org/licenses/mit-license.php
#
# 開発履歴
#  (1)2025/09/14  1.00  新規開発
#  (2)2025/09/15  1.01  mp4ファイル終了時の処理を変更
#  (3)2025/09/27  1.01  YOLOで使用するデバイスを設定する。
#
#=============================================================================

# パトライトを起動するためserialをインストールする
#    pip install serial

# PATLITEの制御情報の定義
#     型番：PHE3FB
#
COM="COM3"
bitRate=9600
OnMsg=b"@??130!"
OffMsg=b"@??030!"

import tkinter as tk
from tkinter import simpledialog
import tkinter.messagebox
import tkinter.filedialog
import torch

import cv2
from cv2_enumerate_cameras import enumerate_cameras

import PIL.ImageTk
from ultralytics import YOLO
from logging import getLogger
import time
import datetime
import serial
import platform

#----------------------------------------
# 各種定義情報
#----------------------------------------
D_WINDOW_TITLE  = "ビデオ画像分析プログラム (1.02)"
D_WINDOW_WIDTH  = 1480
D_WINDOW_HEIGHT = 740
D_WINDOW_ADJUST = 30

D_FRAME_WIDTH   = 1280             # 解像度の設定：HD（ハイビジョン）の解像度 
D_FRAME_HEIGHT  = 720

D_YOLO_MODEL    = "yolo11x.pt"     # YOLOで使用するモデル
D_YOLO_DEVICE   = "cuda:0"         # YOLOで使用するデバイス　cpu, cuda:0
D_YOLO_LOGGER   = "OFF"            # YOLOのログ出力　ON, OFF
D_YOLO_CONF     = 0.6              # 検出の最小信頼度閾値

D_YOLO_CLASSES  = [0, 1, 2, 3, 5, 7, 15, 16, 17, 18, 19, 20, 21]  # 予測をクラスIDのセットにフィルタリング
                                   # 0: 'person', 1: 'bicycle', 2: 'car', 3: 'motorcycle', 4: 'airplane'
                                   # 5: 'bus', 6: 'train', 7: 'truck'
                                   # 15: 'cat', 16: 'dog', 17: 'horse', 18: 'sheep', 19: 'cow', 20: 'elephant', 21: 'bear'
D_YOLO_ALERT   = {'bear'}          # アラートを生成するクラス名の集合

#----------------------------------------
# グローバル変数
#----------------------------------------
# tkinter情報
g_root = None       # ルートウィンドウ
g_view = None       # アプリ内のウィジェット
g_controller = None # コントローラ

# ビデオ情報
g_cap = None        # VideoCaptureのインスタンス
g_video_mode = 0    # 0:WebCAM  1:mp4
g_webcam_id = 0     # WebCAMのID
g_file_path = ""    # mp4のファイルパス
g_start_f = 0       # ビデオの動作フラッグ 0:停止 1:動作中

# YOLO情報
g_model = None
g_yolo_start_f = 0  # 0:YOLO停止 1:YOLO動作

# パトライト情報
g_alert_f = 0       # 0:未使用 1:使用


#----------------------------------------

# 画面の作成と表示を行うViewクラスの定義
class View():
    def __init__(self, app):

        self.master = app
        self.line = 0
        # アプリ内のウィジェットを作成
        self.create_widgets()

    # 画面の要素を定義する
    def create_widgets(self):

        #---------------------------------------
        #  ツールバー
        #---------------------------------------
        # ツールバー用Frame
        self.toolbar = tk.Frame(self.master)

        # ツールボタン
        self.set_button = tk.Button(self.toolbar, text = "動画選択", width = 8)
        self.start_button = tk.Button(self.toolbar, text = "映像開始", width = 8)
        self.stop_button = tk.Button(self.toolbar, text = "映像停止", width = 8)
        self.alert_button = tk.Button(self.toolbar, text = "警報選択", width = 8)

        self.label01 = tk.Label(self.toolbar, text = "　　　　　　　　　　　　　【入力動画情報】", width = 34)
        self.label02 = tk.Label(self.toolbar, text = "WEBカメラ     ID:", width = 14)
        self.label03 = tk.Label(self.toolbar, text = "0", width = 80, anchor="w")

        # ボタンをフレームに配置
        self.set_button.pack(side = tk.LEFT, padx = 5)
        self.start_button.pack(side = tk.LEFT)
        self.stop_button.pack(side = tk.LEFT, padx = 5)
        self.alert_button.pack(side = tk.LEFT)

        self.label01.pack(side = tk.LEFT, padx = 5)
        self.label02.pack(side = tk.LEFT)
        self.label03.pack(side = tk.LEFT)

        # ツールバーをウィンドの上に配置
        self.toolbar.pack(fill = tk.X)
       
        #---------------------------------------
        #  ステータスバー
        #---------------------------------------
        # ツールバー用Frame
        self.statusbar = tk.Frame(self.master, relief = tk.SUNKEN, bd = 2)
        # ステータスラベル
        label = tk.Label(self.statusbar, text = "Copyright (c) 2025 合同会社真庭ネットエンジニアリング All rights reserved.")
        # ラベルをフレームに配置
        label.pack(side = tk.RIGHT)
        # ステータスバーをウィンドの下に配置
        self.statusbar.pack(side = tk.BOTTOM, fill = tk.X)

        #---------------------------------------
        #  右カラム
        #---------------------------------------
        # 右カラム用Frame
        self.column = tk.Frame(self.master, relief = tk.SUNKEN, bd = 2, width = 200)
        self.column.propagate(False) # フーレムサイズの自動調整を無効にする
        
        self.labelFrame1 = tk.LabelFrame(
            self.column,
            padx = 3,
            pady = 3,
            text = "監視操作",
            height=148,
            width=160
            )
        self.labelFrame1.propagate(False)
        self.labelFrame1.pack()
        
        self.start_yolo_button = tk.Button(
            self.labelFrame1,
            bg = 'white',
            width=10,
            text="YOLO開始"
        )
        self.start_yolo_button.pack(pady=1)

        self.stop_yolo_button = tk.Button(
            self.labelFrame1,
            bg = 'white',
            width=10,
            text="YOLO停止"
        )
        self.stop_yolo_button.pack(pady=1)
        
        self.reset_button = tk.Button(
            self.labelFrame1,
            bg = 'white',
            width=10,
            text="リセット"
        )
        self.reset_button.pack(pady=1)
        
        self.test_button = tk.Button(
            self.labelFrame1,
            bg = 'white',
            width=10,
            text="テスト"
        )
        self.test_button.pack(pady=1)
        
        # 監視状態を表示するフレームの作成と配置    
        self.labelFrame2 = tk.LabelFrame(
            self.column,
            padx = 3,
            pady = 3,
            text = "監視状態",
            height=250,
            width=160
            )
        self.labelFrame2.propagate(False)
        self.labelFrame2.pack()
        
        # 監視状態を表示するアイコンを定義             
        self.status_LED = tk.Button(
            self.labelFrame2,
            bg = 'white',
            height=3,
            width=10,
            text="監視状態"
        )
        self.status_LED.pack()
        self.status_label = tk.Label(
            self.labelFrame2,
            width=33,
            text="白色　監視停止 \n緑色　監視実行"
        )
        self.status_label.pack()
        
        # モニタ状態を表示するアイコンを定義
        self.monitor_LED = tk.Button(
            self.labelFrame2,
            bg = 'white',
            height=3,
            width=10,
            text="熊検知"
        )
        self.monitor_LED.pack()
        self.monitor_label = tk.Label(
            self.labelFrame2,
            width=33,
            text="白色　監視停止\n緑色　未検知　\n赤色　熊検知"
        )
        self.monitor_label.pack()
        
        # 右カラムをウィンドの右に配置
        self.column.pack(side = tk.RIGHT, fill = tk.Y)

        #---------------------------------------
        #  キャンバスの領域(canvas1)
        #---------------------------------------
        self.frame = tk.Frame(self.master, relief = tk.SUNKEN, bd = 2, bg = 'dark cyan')
        self.frame.pack(expand = True, fill = tk.BOTH)

        self.canvas1 = tk.Canvas(self.frame, width= D_FRAME_WIDTH, height=D_FRAME_HEIGHT)
        self.canvas1.pack()

# WEBカメラの一覧(インデックス、名前)を取得する。
#   (参考URL)https://pypi.org/project/cv2-enumerate-cameras/
def getCameraDic():
    system = platform.system()
    camera_dic = {}

    if system == "Windows":
        api = cv2.CAP_DSHOW
    elif system == "Darwin":
        api = cv2.CAP_AVFOUNDATION
    elif system == "Linux":
        api = cv2.CAP_V4L2
    else:
        return None

    camera_list = enumerate_cameras(api)
    camera_dic = {
        camera_info.index: camera_info.name
        for camera_info in camera_list
        }
    print(camera_dic)
    return camera_dic 

# 映像選択用ダイアログ
#    (参考URL)https://qiita.com/kato_shohei/items/6898a0f9ec0ab14cb41f
class VideoDialog(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)

        self.geometry('750x250')
        self.title("動画選択")
        self.focus_set()
        self.grab_set()               # モーダルにする

        # ウィンドウを閉じる動作を上書き
        self.protocol('WM_DELETE_WINDOW', self.destroy)

        # 入力選択用Frame
        self.select_frame_o = tk.Frame(self,
            padx = 10,
            pady = 10)

        self.select_frame_o.pack(side="top", fill="both", expand=False)

        self.select_frame = tk.LabelFrame(self.select_frame_o,
            padx = 5,
            pady = 5,
            text = "動画の選択",
            height=148,
            width=740
            )
        self.select_frame.propagate(False)
        self.select_frame.pack(side="left")

        self.label1 = tk.Label(self.select_frame, text='動画の入力方法を選択してください　　　　　　　　　')
        self.label1.grid(row=0, column=0)

        # 選択されたオプションを格納するための変数
        self.selected_option = tk.StringVar(value=0)

        # ラジオボタンの作成
        radiobutton01 = tk.Radiobutton(self.select_frame, text="WEBカメラの動画", variable=self.selected_option, value="1", command=self.on_radio1)
        radiobutton01.grid(row=1, column=0, sticky="w")

        self.label01 = tk.Label(self.select_frame, text="以下のWEBカメラからWEBカメラを選択してください")
        self.label01.grid(row=2, column=0, padx=10)
        self.label01.grid_forget()

        self.entry01 = tk.Entry(self.select_frame, width=10)
        self.entry01.grid(row=2, column=1, padx=2)
        self.entry01.grid_forget()

        self.label02 = tk.Label(self.select_frame, text="Label")
        self.label02.grid(row=3, column=0, sticky="w")
        self.label02.grid_forget()

        radiobutton02 = tk.Radiobutton(self.select_frame, text="mp4ビデオの動画", variable=self.selected_option, value="2", command=self.on_radio2)
        radiobutton02.grid(row=4, column=0, sticky="w")

        self.label03 = tk.Label(self.select_frame, text="以下のビデオファイルが選択されました")
        self.label03.grid(row=5, column=0, sticky="w")
        self.label03.grid_forget()

        self.label04 = tk.Label(self.select_frame, text="Label")
        self.label04.grid(row=6, column=0, sticky="w")
        self.label04.grid_forget()

        # ボタン用Frame
        self.btn_frame = tk.Frame(self,
            padx = 70,
            pady = 10,
            height=50,
            width=140)
        self.btn_frame.pack(side="bottom")

        self.ok_button = tk.Button(self.btn_frame, text = "OK", width = 8, command=self.click_ok)
        self.cancel_button = tk.Button(self.btn_frame, text = "Cancel", width = 8, command=self.click_cancel)

        self.ok_button.pack(side=tk.LEFT, padx = 5)
        self.cancel_button.pack(side=tk.LEFT, padx = 5)

    def on_radio1(self):
        # Webカメラの情報を取得する。 
        self.label02["text"]=getCameraDic()
        
        # Webカメラの設定情報を表示する
        self.label01.grid(row=2, column=0, sticky="w", padx=10)
        self.entry01.grid(row=2, column=1, padx=10)
        self.label02.grid(row=3, column=0, sticky="w", padx=20)

        # ビデオの入力情報を消す
        self.label03.grid_forget()
        self.label04.grid_forget()

        self.video_mode = 0
        self.webcam_id = self.entry01.get()
        print("webcam select")

    def on_radio2(self):

        file_path = tkinter.filedialog.askopenfilename()
        self.label04["text"]=file_path

        self.label01.grid_forget()
        self.entry01.grid_forget()
        self.label02.grid_forget()

        self.label03.grid(row=5, column=0, sticky="w", padx=10)
        self.label04.grid(row=6, column=0, sticky="w", padx=20)

        self.video_mode = 1
        self.file_path = file_path
        print("mp4 select")  

    def destroy(self):
        self.master.focus_set()
        super().destroy()

    def click_ok(self):
        global g_video_mode
        global g_webcam_id
        global g_file_path
        global g_view       # アプリ内のウィジェット

        self.webcam_id = self.entry01.get()
        print(self.webcam_id)
        print(self.label04["text"])

        g_video_mode = self.video_mode
        g_webcam_id  = self.webcam_id
        g_file_path  = self.label04["text"]

        if g_video_mode == 0 :
            g_view.label02["text"] = "WEBカメラ     ID:"
            g_view.label03["text"] = g_webcam_id
        else :
            g_view.label02["text"] = "mp4ファイル PATH:"
            g_view.label03["text"] = g_file_path

        self.destroy()

    def click_cancel(self):
        self.destroy()

class Dialog2(simpledialog.Dialog):

    def body(self, master):
        self.var = tk.IntVar()
        rdo1 = tk.Radiobutton(master, value=0, variable=self.var, command=self.switchButtonState, text='パトライト連携：なし').pack(side=tk.TOP, padx=1, pady=5)
        rdo2 = tk.Radiobutton(master, value=1, variable=self.var, command=self.switchButtonState, text='パトライト連携：あり').pack(side=tk.TOP, padx=1, pady=5)

    def buttonbox(self):
        box = tk.Frame(self)
        self.button1 = tk.Button(box, text="OK", width=10, command=self.ok, state=tk.DISABLED)
        self.button1.pack(side=tk.LEFT, padx=5, pady=5)
        self.button2 = tk.Button(box, text="Cancel", width=10, command=self.cancel)
        self.button2.pack(side=tk.LEFT, padx=5, pady=5) 

        box.pack() 

    def switchButtonState(self):
        # ボタンの有効化
        if self.button1['state'] == tk.DISABLED:
            self.button1['state'] = tk.NORMAL 

    def apply(self):
        # ダイアログボックスを閉じた後にラジオボタン選択結果出力
        global g_alert_f    # 0:未使用 1:使用

        g_alert_f = self.var.get()


# コントローラを定義するControllerクラス
class Controller():

    # 定数定義
    INTERVAL = 1000			#　1000ms毎に実行する。
   
    def __init__(self, app, view):
        self.master = app
        self.view = view
        
        self.start_f = 0	# 開始フラッグ
        self.last_pos = 0	# ログファイルの読み込み位置
        self.alert_flag = 0
        self.patlate_f = 0

        self.set_events()
 
    # 受け付けるイベントを設定する
    def set_events(self):
        # 画像の描画用のタイマーセット
        self.master.after(Controller.INTERVAL, self.timer)

        # ボタン押し下げイベントハンドラの設定
        self.view.start_button['command'] = self.push_start_button
        self.view.stop_button['command'] = self.push_stop_button
        self.view.set_button['command'] = self.push_set_button
        self.view.alert_button['command'] = self.push_alert_button

        self.view.start_yolo_button['command'] = self.push_start_yolo_button
        self.view.stop_yolo_button['command'] = self.push_stop_yolo_button
        self.view.reset_button['command'] = self.push_reset_button
        self.view.test_button['command'] = self.push_test_button

    #一定間隔で各種処理を実行する
    def timer(self):  

        if self.alert_flag > 0:
            self.alert_flag = self.alert_flag - 1
        if self.alert_flag == 0:
            if self.patlate_f == 1:
                # パトライトを消灯
                self.patlate_off()              
        
        # 再度タイマー設定
        self.master.after(Controller.INTERVAL, self.timer)

    # 映像開始ボタンが押された時の処理
    def push_start_button(self):
        global g_start_f
        global g_yolo_start_f
        global g_cap
        global g_video_mode
        global g_webcam_id
        global g_file_path

        g_start_f = 1
        g_yolo_start_f = 0

        # YOLOのボタンを無効化する
        g_view.start_yolo_button["state"] = "normal"
        g_view.stop_yolo_button["state"] = "normal"

        # 監視状態をクリアする
        self.push_stop_yolo_button()

        # Webカメラ、またはMP4の選択
        print(f"camera start: {g_video_mode}")
        if g_video_mode == 0 :
       
            print(f"webcam_id: {g_webcam_id}")
            g_cap = cv2.VideoCapture(int(g_webcam_id))

        else:
            print(f"mp4 file path: {g_file_path}")
#            g_cap = cv2.VideoCapture(g_file_path, cv2.CAP_FFMPEG)
            g_cap = cv2.VideoCapture(g_file_path)

        width, height = 1280, 720
        g_cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        g_cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        g_cap.set(cv2.CAP_PROP_FPS, 30)

        # カメラを起動する
        camera()
        
    # 監視停止ボタンが押された時の処理
    def push_stop_button(self):
        global g_start_f 

        g_start_f = 0

        # YOLOのボタンを無効化する
        g_view.start_yolo_button["state"] = "disabled"
        g_view.stop_yolo_button["state"] = "disabled"

        # 監視状態をクリアする
        self.push_stop_yolo_button()

    # 設定ボタンが押された時の処理
    def push_set_button(self):

        VideoDialog(g_root)

    # 設定ボタンが押された時の処理
    def push_alert_button(self):

        d = Dialog2(g_root)


    # YOLO開始ボタンが押された時の処理
    def push_start_yolo_button(self):
        global g_yolo_start_f 

        g_yolo_start_f = 1

        g_view.status_LED.configure(bg = 'green')
        g_view.monitor_LED.configure(bg = 'green')
        
    # YOLO停止ボタンが押された時の処理
    def push_stop_yolo_button(self):
        global g_yolo_start_f 

        g_yolo_start_f = 0

        # パトライトを消灯
        if self.patlate_f == 1:
            self.patlate_off()
            
        g_view.status_LED.configure(bg = 'white')
        g_view.monitor_LED.configure(bg = 'white')
  

    # リセットボタンが押された時の処理
    def push_reset_button(self):
        
        self.patlate_off()

    # テストボタンが押された時の処理 
    def push_test_button(self):
        self.alert_flag = 10
        
        self.patlate_on()

    # パトライトを点灯
    def patlate_on(self):
        global g_alert_f

        if self.patlate_f == 0 :
            self.view.monitor_LED.configure(bg = 'red')
            self.patlate_f = 1
        
            if g_alert_f == 1 :
                ser = serial.Serial(COM, bitRate, timeout=None)
                ser.write(OnMsg)
                ser.close()

    # パトライトを消灯
    def patlate_off(self): 
        global g_alert_f

        self.view.monitor_LED.configure(bg = 'green')
        self.patlate_f = 0
       
        if g_alert_f == 1 :
            ser = serial.Serial(COM, bitRate,timeout=None)
            ser.write(OffMsg)
            ser.close()

# 画像を読み込みYOLOで物体検出を行う
def camera():
    global g_root          # ルートウィンドウ
    global g_view          # アプリ内のウィジェット
    global g_model         # YOLOv11のモデル
    global g_yolo_start_f  # 0:YOLO停止 1:YOLO動作
    global g_cap           # VideoCaptureのインスタンス
    global g_start_f       # ビデオの動作フラッグ 0:停止 1:動作中

    # フレームサイズの設定 
    frameWidth  = D_FRAME_WIDTH
    frameHeight = D_FRAME_HEIGHT

    # ビデオからフレームを読み込む
    ret, frame = g_cap.read()
    if ret == False :
        g_start_f = 0
        g_view.canvas1.delete("all")
        g_view.canvas1.create_text(100, 100, text="mp4ビデオが終了しました。", anchor="sw", font=("HG丸ｺﾞｼｯｸM-PRO",24))

        # 監視状態をクリアする
        g_controller.push_stop_button()
        return

    # フレームサイズを変更する
    frame = cv2.resize(frame, (frameWidth, frameHeight))

    if g_yolo_start_f == 1:
        # YOLOの推論を実行
        #   推論(model.predict)で返される値
        #   (参考URL) https://sakura-system.com/?p=4070
        results = g_model.predict(frame , conf=D_YOLO_CONF, classes=D_YOLO_CLASSES )

        for res in results:	# 検知対象の数だけLoop
            for box in res.boxes:
                cls = int(box.cls[0].item()) # クラス
                clsnm = res.names[cls]   # クラス名

                # アラートを生成するかを確認
                if clsnm in D_YOLO_ALERT :
                    g_controller.alert_flag = 5
                    g_controller.patlate_on()

        # YOLOの推論結果をフレームに描画
        annotated_frame = results[0].plot()
    else :
        annotated_frame = frame

    # BGR（青、緑、赤）をRGB（赤、緑、青）の順に変換
    frame = cv2.cvtColor(annotated_frame, cv2.COLOR_BGR2RGB)  
    g_root.photo = PIL.ImageTk.PhotoImage(image = PIL.Image.fromarray(frame)) 
    g_view.canvas1.create_image(0,0, image= g_root.photo, anchor = tk.NW)

    if g_start_f == 0 :
        g_view.canvas1.delete("all")
        g_view.canvas1.create_text(100, 100, text="映像入力を停止しました。", anchor="sw", font=("HG丸ｺﾞｼｯｸM-PRO",24))
        return

    # 第一パラメータの周期は2ms～30msでチューニングする。  
    g_root.after(2, camera)

# メインプログラム
def main():
    global g_root          # ルートウィンドウ
    global g_view          # アプリ内のウィジェット
    global g_controller    # コントローラ
    global g_model         # YOLOv11のモデル

    # ルートウィンドウの作成
    g_root = tk.Tk()
    g_root.title(D_WINDOW_TITLE)

    # ウィンドウサイズ
    window_width      = D_WINDOW_WIDTH
    window_height     = D_WINDOW_HEIGHT
    window_adjustment = D_WINDOW_ADJUST

    # モニターとウィンドウの中央から座標を取得
    screen_width = g_root.winfo_screenwidth()
    screen_height = g_root.winfo_screenheight()
    x_coordinate = (screen_width // 2) - (window_width // 2)                       # モニター中央-ウィンドウ半分
    y_coordinate = (screen_height // 2) - (window_height // 2) - window_adjustment # モニター中央-ウィンドウ半分 - 調整
    g_root.geometry(f"{window_width}x{window_height}+{x_coordinate}+{y_coordinate}")

    #-------------------------------------------------------------
    # YOLOv11の設定を行う
    # (1)使用するモデルのロード
    # (2)デバイスの設定
    # (3)コンソール出力の要否
    #   
    #-------------------------------------------------------------

    # YOLOv8で検出時のコンソール出力の要否を設定する。
    logger = getLogger('ultralytics')
    if D_YOLO_LOGGER == "OFF" :
        logger.disabled = True

    # YOLOで使用するモデルとデバイスを設定する。
    g_model = YOLO(D_YOLO_MODEL) 
    g_model.to(D_YOLO_DEVICE)

    print(f"YOLOで使用するモデル   = {D_YOLO_MODEL}") 
    print(f"YOLOで使用するデバイス = {g_model.device}") 

    # 画面を作成する
    g_view = View(g_root)
    g_view.start_yolo_button["state"] = "disabled"
    g_view.stop_yolo_button["state"] = "disabled"

    # コントローラを定義する
    g_controller = Controller(g_root, g_view)

    # イベントの待ち合わせを行う
    g_root.mainloop()

# pythonプログラムから実行された場合にmain（）プログラムを実行する
if __name__ == "__main__":
    main()

