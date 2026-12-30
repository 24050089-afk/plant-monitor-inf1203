import sys
from pathlib import Path
import cv2
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QTimer, QSize
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QBrush, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QListWidget, QListWidgetItem, QListView, QLabel, QComboBox,
    QMessageBox, QSplitter, QSpinBox, QTabWidget)
from las import CLASSES
from las.project import Project


def read_image(path):
    try:
        raw = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(raw, cv2.IMREAD_COLOR) if raw.size else None
    except (OSError, ValueError, cv2.error):
        return None


CLASS_COLORS = (
    "#e97773", "#69c99b", "#20b7c8",
    "#d1db45", "#d54343", "#4d9fe6",
)


def class_icon(index):
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(CLASS_COLORS[index]))
    return QIcon(pixmap)


class CapturePanel(QWidget):
    captured = Signal(str)

    def __init__(self, project=None, parent=None):
        super().__init__(parent)
        self.project = project
        self.camera = None
        self.frame = None
        self.remaining = 0
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("XEM TRỰC TIẾP TỪ CAMERA"))
        self.preview = QLabel("Đang mở camera…")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(640, 420)
        self.preview.setStyleSheet("background:#111713;border:1px solid #58735d;border-radius:6px")
        layout.addWidget(self.preview, 1)
        controls = QHBoxLayout(); layout.addLayout(controls)
        controls.addWidget(QLabel("Chọn camera"))
        self.camera_choice = QComboBox()
        for index in range(6): self.camera_choice.addItem(f"Camera {index}", index)
        controls.addWidget(self.camera_choice)
        reopen = QPushButton("Xem camera đã chọn"); reopen.clicked.connect(self.open_camera); controls.addWidget(reopen)
        self.single = QPushButton("Chụp 1 ảnh"); self.single.clicked.connect(self.take_photo); controls.addWidget(self.single)
        controls.addWidget(QLabel("Số ảnh"))
        self.count = QSpinBox(); self.count.setRange(2, 50); self.count.setValue(5); controls.addWidget(self.count)
        self.burst = QPushButton("Chụp loạt"); self.burst.clicked.connect(self.start_burst); controls.addWidget(self.burst)
        self.stop_burst = QPushButton("Dừng"); self.stop_burst.clicked.connect(self.end_burst); self.stop_burst.setEnabled(False); controls.addWidget(self.stop_burst)
        self.message = QLabel("Ảnh chụp được lưu vào project/images."); layout.addWidget(self.message)
        self.preview_timer = QTimer(self); self.preview_timer.timeout.connect(self.next_frame)
        self.burst_timer = QTimer(self); self.burst_timer.setInterval(700); self.burst_timer.timeout.connect(self.take_photo)

    def activate(self):
        if self.project and self.camera is None:
            self.open_camera()

    def deactivate(self):
        self.end_burst()
        self.preview_timer.stop()
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        self.frame = None
        self.single.setEnabled(False)
        self.burst.setEnabled(False)
        self.preview.clear()
        self.preview.setText("Chọn camera để xem trực tiếp")

    def open_camera(self):
        self.end_burst()
        self.preview_timer.stop()
        if self.camera is not None:
            self.camera.release()
        index = self.camera_choice.currentData()
        self.camera = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not self.camera.isOpened():
            self.camera.release()
            self.camera = cv2.VideoCapture(index)
        if not self.camera.isOpened():
            self.camera.release(); self.camera = None; self.frame = None
            self.preview.clear(); self.preview.setText("Không có hình từ camera")
            self.message.setText(f"Không mở được camera {index}. Kiểm tra quyền camera và ứng dụng đang dùng webcam.")
            self.single.setEnabled(False); self.burst.setEnabled(False)
            return
        self.single.setEnabled(True); self.burst.setEnabled(True)
        self.message.setText(f"Camera {index} đã sẵn sàng.")
        self.preview_timer.start(50)

    def next_frame(self):
        if self.camera is None: return
        ok, frame = self.camera.read()
        if not ok:
            self.message.setText("Mất hình từ camera. Bấm Mở camera để thử lại.")
            self.preview_timer.stop(); self.frame = None; return
        self.frame = frame
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        pix = QPixmap.fromImage(QImage(rgb.data, w, h, w*3, QImage.Format.Format_RGB888).copy())
        self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def take_photo(self):
        if self.project is None:
            self.message.setText("Dự án chưa sẵn sàng.")
            return
        if self.frame is None:
            self.message.setText("Chưa có khung hình để chụp.")
            self.end_burst(); return
        try:
            key = self.project.add_capture(self.frame.copy())
        except Exception as exc:
            self.message.setText(f"Không lưu được ảnh: {exc}")
            self.end_burst(); return
        self.captured.emit(key)
        if self.remaining:
            self.remaining -= 1
            self.message.setText(f"Đã lưu {key.split('/')[-1]} · còn {self.remaining} ảnh")
            if self.remaining == 0: self.end_burst()
        else:
            self.message.setText(f"Đã lưu {key.split('/')[-1]}")

    def start_burst(self):
        if self.frame is None: return
        self.remaining = self.count.value()
        self.burst.setEnabled(False); self.single.setEnabled(False); self.stop_burst.setEnabled(True)
        self.burst_timer.start()
        self.take_photo()

    def end_burst(self):
        self.burst_timer.stop(); self.remaining = 0
        self.burst.setEnabled(self.camera is not None)
        self.single.setEnabled(self.camera is not None)
        self.stop_burst.setEnabled(False)

    def closeEvent(self, event):
        self.deactivate()
        super().closeEvent(event)


class Canvas(QWidget):
    changed = Signal()
    draft_changed = Signal(int)
    polygon_closed = Signal(object)

    def __init__(self):
        super().__init__()
        self.image = None
        self.masks = []
        self.selected = -1
        self.drag = None
        self.pan_anchor = None
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.drawing = None
        self.drawing_class = None
        self.setMinimumSize(500, 380)
        self.setMouseTracking(True)

    def set_image(self, image, masks, selected):
        self.image, self.masks, self.selected = image, masks, selected
        self.drawing = None
        self.drawing_class = None
        self.zoom = 1.0
        self.pan_x = self.pan_y = 0.0
        self.update()

    def cancel_polygon(self):
        self.drawing = None
        self.update()

    def transform(self):
        if self.image is None:
            return 1, 0, 0
        h, w = self.image.shape[:2]
        scale = min(self.width()/w, self.height()/h) * self.zoom
        return scale, (self.width()-w*scale)/2 + self.pan_x, (self.height()-h*scale)/2 + self.pan_y

    def zoom_at(self, position, steps):
        if self.image is None or not steps:
            return
        scale, ox, oy = self.transform()
        x, y = (position.x()-ox)/scale, (position.y()-oy)/scale
        h, w = self.image.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            return
        new_zoom = min(12.0, max(1.0, self.zoom * 1.2 ** steps))
        if new_zoom == self.zoom:
            return
        self.zoom = new_zoom
        if new_zoom == 1.0:
            self.pan_x = self.pan_y = 0.0
        else:
            new_scale = min(self.width()/w, self.height()/h) * new_zoom
            self.pan_x = position.x() - (self.width()-w*new_scale)/2 - x*new_scale
            self.pan_y = position.y() - (self.height()-h*new_scale)/2 - y*new_scale
        self.update()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        self.zoom_at(event.position(), delta / 120.0)
        event.accept()

    def image_point(self, pos):
        scale, ox, oy = self.transform()
        x, y = (pos.x()-ox)/scale, (pos.y()-oy)/scale
        if self.image is None or not (0 <= x < self.image.shape[1] and 0 <= y < self.image.shape[0]):
            return None
        return [round(x), round(y)]

    def nearest(self, point):
        if self.selected < 0 or self.selected >= len(self.masks) or point is None:
            return None
        pts = self.masks[self.selected]["points"]
        scale, _, _ = self.transform()
        distances = [((x-point[0])**2+(y-point[1])**2)**.5*scale for x,y in pts]
        if not distances or min(distances) > 14:
            return None
        return distances.index(min(distances))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self.zoom > 1.0:
            self.pan_anchor = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        point = self.image_point(event.position())
        if self.drawing is None and point is not None and event.button() == Qt.MouseButton.LeftButton:
            if self.nearest(point) is None and self.drawing_class in range(len(CLASSES)):
                self.drawing = []
                self.selected = -1
        if self.drawing is not None:
            if event.button() == Qt.MouseButton.LeftButton and point is not None:
                if self.drawing:
                    scale, _, _ = self.transform()
                    first = self.drawing[0]
                    distance = ((point[0]-first[0])**2+(point[1]-first[1])**2)**.5*scale
                    if distance <= 14:
                        if len(self.drawing) >= 3:
                            self.polygon_closed.emit([p[:] for p in self.drawing])
                        else:
                            self.draft_changed.emit(len(self.drawing))
                        return
                if not self.drawing or self.drawing[-1] != point:
                    self.drawing.append(point)
            elif event.button() == Qt.MouseButton.RightButton and self.drawing:
                self.drawing.pop()
            self.draft_changed.emit(len(self.drawing))
            self.update()
            return
        idx = self.nearest(point)
        if idx is not None and event.button() == Qt.MouseButton.RightButton:
            pts = self.masks[self.selected]["points"]
            if len(pts) > 3:
                pts.pop(idx)
                self.masks[self.selected]["status"] = "approved"
                self.changed.emit(); self.update()
        elif idx is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drag = idx

    def mouseMoveEvent(self, event):
        if self.pan_anchor is not None:
            delta = event.position() - self.pan_anchor
            self.pan_x += delta.x()
            self.pan_y += delta.y()
            self.pan_anchor = event.position()
            self.update()
            return
        point = self.image_point(event.position())
        if self.drag is not None and point is not None:
            self.masks[self.selected]["points"][self.drag] = point
            self.masks[self.selected]["status"] = "approved"
            self.changed.emit(); self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_anchor = None
            self.unsetCursor()
        self.drag = None

    def mouseDoubleClickEvent(self, event):
        if self.drawing is not None: return
        point = self.image_point(event.position())
        if point is None or not (0 <= self.selected < len(self.masks)):
            return
        pts = self.masks[self.selected]["points"]
        scale, _, _ = self.transform()
        best = min(range(len(pts)), key=lambda i: self._segment_distance(point, pts[i], pts[(i+1)%len(pts)]))
        pts.insert(best+1, point)
        self.masks[self.selected]["status"] = "approved"
        self.changed.emit(); self.update()

    @staticmethod
    def _segment_distance(p, a, b):
        vx,vy = b[0]-a[0], b[1]-a[1]
        t = max(0,min(1,((p[0]-a[0])*vx+(p[1]-a[1])*vy)/(vx*vx+vy*vy or 1)))
        return (p[0]-a[0]-t*vx)**2+(p[1]-a[1]-t*vy)**2

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#171c19"))
        if self.image is None:
            painter.setPen(QColor("#aab5ab")); painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chụp ảnh hoặc thêm ảnh vào project/images")
            return
        rgb = cv2.cvtColor(self.image, cv2.COLOR_BGR2RGB)
        h,w = rgb.shape[:2]
        qimg = QImage(rgb.data,w,h,w*3,QImage.Format.Format_RGB888).copy()
        scale, ox, oy = self.transform()
        painter.drawImage(QRectF(ox,oy,w*scale,h*scale),qimg)
        for i,m in enumerate(self.masks):
            pts = [QPointF(ox+x*scale,oy+y*scale) for x,y in m["points"]]
            if len(pts)<3: continue
            cls = m.get("class")
            color = QColor(CLASS_COLORS[cls] if isinstance(cls,int) and 0 <= cls < len(CLASS_COLORS) else "#aab5ab")
            fill = QColor(color); fill.setAlpha(45 if i==self.selected else 22)
            painter.setPen(QPen(color, 2.5 if i==self.selected else 1.5)); painter.setBrush(QBrush(fill))
            painter.drawPolygon(pts)
            if cls in range(len(CLASSES)):
                painter.setPen(QColor("#f7faf5"))
                painter.drawText(pts[0]+QPointF(8,-8),CLASSES[cls])
            if i==self.selected:
                painter.setBrush(QColor("#f5f7ef"))
                for pt in pts: painter.drawEllipse(pt,4,4)
        if self.drawing is not None:
            pts = [QPointF(ox+x*scale, oy+y*scale) for x,y in self.drawing]
            draft_color = QColor(CLASS_COLORS[self.drawing_class] if self.drawing_class in range(len(CLASS_COLORS)) else "#f9d37b")
            painter.setPen(QPen(draft_color, 2.5))
            painter.setBrush(draft_color)
            for start,end in zip(pts,pts[1:]): painter.drawLine(start,end)
            for pt in pts: painter.drawEllipse(pt,4,4)


class Window(QMainWindow):
    def __init__(self, project_dir=None, auto_camera=True):
        super().__init__()
        self.setWindowTitle("Leaf Annotation Studio")
        self.resize(1380,850)
        self.project_dir = Path(project_dir) if project_dir else Path(__file__).resolve().parent / "project"
        self.export_root = self.project_dir.parent / "source"
        self.project = None
        self.key = None
        self.build_ui()
        self.open_project()
        self.tabs.setCurrentIndex(0 if auto_camera else 1)
        if auto_camera and self.project:
            QTimer.singleShot(0, self.camera_panel.activate)

    def build_ui(self):
        shell=QWidget(); self.setCentralWidget(shell); layout=QVBoxLayout(shell); layout.setSpacing(12)
        top=QHBoxLayout(); layout.addLayout(top)
        title=QLabel("Leaf Annotation Studio"); title.setObjectName("title"); top.addWidget(title); top.addStretch()
        for label,slot in [("Nạp lại ảnh",self.open_project),("Xuất YOLO",self.export)]:
            b=QPushButton(label); b.clicked.connect(slot); top.addWidget(b)
        self.tabs=QTabWidget(); layout.addWidget(self.tabs,1)
        self.camera_panel=CapturePanel()
        self.camera_panel.captured.connect(self.capture_added)
        self.tabs.addTab(self.camera_panel,"Chụp ảnh")
        annotation=QWidget(); annotation_layout=QVBoxLayout(annotation)
        splitter=QSplitter(); annotation_layout.addWidget(splitter,1)
        self.tabs.addTab(annotation,"Gán nhãn")
        self.tabs.currentChanged.connect(self.on_tab_changed)
        left=QWidget(); left.setMinimumWidth(225); left.setMaximumWidth(310); ll=QVBoxLayout(left)
        ll.addWidget(QLabel("BỘ SƯU TẬP ẢNH"))
        self.gallery_filter=QComboBox(); self.gallery_filter.addItems(["Tất cả", "Ảnh nhập", "Ảnh chụp"])
        self.gallery_filter.currentIndexChanged.connect(self.refresh_gallery); ll.addWidget(self.gallery_filter)
        self.images=QListWidget(); self.images.currentItemChanged.connect(lambda item,_: self.select_image(item.data(Qt.ItemDataRole.UserRole) if item else None)); ll.addWidget(self.images)
        self.folder_info=QLabel("Ảnh chụp và ảnh tự thêm cùng nằm trong project/images.")
        self.folder_info.setWordWrap(True); ll.addWidget(self.folder_info)
        splitter.addWidget(left)
        center=QWidget(); cl=QVBoxLayout(center); self.canvas=Canvas(); self.canvas.changed.connect(self.persist); self.canvas.draft_changed.connect(lambda n: self.status.setText(f"Đang vẽ: {n} điểm. Nhấp lại điểm đầu để khép mask (ít nhất 3 điểm).")); self.canvas.polygon_closed.connect(self.finish_polygon); cl.addWidget(self.canvas,1)
        cl.addWidget(QLabel("Lăn chuột để phóng to/thu nhỏ · Giữ nút giữa để kéo ảnh · Nhấp lại điểm đầu để lưu mask"))
        splitter.addWidget(center)
        right=QWidget(); right.setMinimumWidth(265); right.setMaximumWidth(345); rl=QVBoxLayout(right)
        rl.addWidget(QLabel("CHỌN LỚP RỒI VẼ NGAY"))
        self.new_class=QComboBox()
        for i,name in enumerate(CLASSES): self.new_class.addItem(class_icon(i),name)
        self.new_class.setCurrentIndex(-1)
        self.new_class.currentIndexChanged.connect(self.class_chosen)
        rl.addWidget(self.new_class)
        rl.addWidget(QLabel("Nhấp quanh lá, rồi nhấp lại điểm đầu để lưu."))
        rl.addSpacing(18); rl.addWidget(QLabel("MASK ĐÃ LƯU")); self.masks=QListWidget(); self.masks.currentRowChanged.connect(self.select_mask); rl.addWidget(self.masks,1)
        rl.addWidget(QLabel("Lớp của mask đang chọn")); self.classes=QComboBox()
        for i,name in enumerate(CLASSES): self.classes.addItem(class_icon(i),name)
        self.classes.currentIndexChanged.connect(self.change_class); rl.addWidget(self.classes)
        delete=QPushButton("Xóa mask đang chọn"); delete.clicked.connect(self.delete_mask); rl.addWidget(delete)
        self.status=QLabel("Đang tạo dự án ảnh…"); self.status.setWordWrap(True); rl.addWidget(self.status)
        splitter.addWidget(right); splitter.setSizes([250,800,300])
        self.setStyleSheet('QMainWindow,QWidget{background:#202821;color:#e7eee6;font:13px "Segoe UI"} #title{font-size:22px;font-weight:600;color:#eff8ec} QPushButton{background:#354b3b;border:1px solid #58735d;border-radius:6px;padding:9px 12px} QPushButton:hover{background:#45634c} QPushButton:disabled{color:#839087;background:#2b342d} QListWidget,QComboBox{background:#182019;border:1px solid #4a5a4c;border-radius:5px;padding:5px} QListWidget::item{padding:5px} QListWidget::item:selected{background:#436d50} QLabel{color:#d3ded2}')

    def open_project(self):
        try: self.project=Project.open_default(self.project_dir)
        except Exception as exc: QMessageBox.critical(self,"Không mở được dự án",str(exc)); return
        self.camera_panel.project=self.project
        self.export_root.mkdir(parents=True,exist_ok=True)
        (self.export_root / "images").mkdir(exist_ok=True)
        (self.export_root / "labels").mkdir(exist_ok=True)
        self.gallery_filter.setCurrentIndex(0)
        self.refresh_gallery()
        self.folder_info.setText(f"Ảnh để gán nhãn: {self.project.root}\nẢnh xuất: {self.export_root / 'images'}\nNhãn xuất: {self.export_root / 'labels'}")
        visible=sum(self.project.image_path(key).is_file() for key in self.project.records)
        missing=len(self.project.records)-visible
        self.status.setText(f"{visible} ảnh · {missing} ảnh thiếu file · Dự án: {self.project.workspace}")

    def refresh_gallery(self, select_key=None):
        if not self.project:return
        mode=self.gallery_filter.currentIndex()
        previous=select_key or (self.images.currentItem().data(Qt.ItemDataRole.UserRole) if self.images.currentItem() else None)
        self.images.blockSignals(True); self.images.clear()
        self.images.setViewMode(QListView.ViewMode.IconMode if mode==2 else QListView.ViewMode.ListMode)
        self.images.setIconSize(QSize(104, 78))
        self.images.setGridSize(QSize(132, 116) if mode==2 else QSize())
        target_row=-1
        for key in self.project.records:
            path=self.project.image_path(key)
            if not path.is_file(): continue
            record=self.project.records[key]
            category=2 if record.get("origin")=="camera" or key.startswith(("@captures/","@processing/")) else 1
            if mode and mode!=category: continue
            label=("Bản cũ · " if key.startswith("@processing/") else "")+key.split("/")[-1] if category==2 else key
            item=QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole,key)
            if category==2:
                image=read_image(path)
                if image is not None:
                    rgb=cv2.cvtColor(image,cv2.COLOR_BGR2RGB)
                    h,w=rgb.shape[:2]
                    pix=QPixmap.fromImage(QImage(rgb.data,w,h,w*3,QImage.Format.Format_RGB888).copy())
                    item.setIcon(QIcon(pix.scaled(104,78,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)))
            self.images.addItem(item)
            if key==previous:target_row=self.images.count()-1
        self.images.blockSignals(False)
        if self.images.count():self.images.setCurrentRow(target_row if target_row>=0 else 0)
        else:
            self.key=None;self.canvas.set_image(None,[],-1);self.masks.clear()

    def on_tab_changed(self,index):
        if index==0:
            self.camera_panel.activate()
        else:
            self.camera_panel.deactivate()

    def capture_added(self,key):
        self.gallery_filter.setCurrentIndex(2)
        self.refresh_gallery(key)
        self.status.setText(f"Đã lưu {key.split('/')[-1]}. Chuyển sang Gán nhãn, chọn lớp rồi vẽ.")

    def select_image(self,key):
        if not self.project or not key:return
        self.key=key; image=read_image(self.project.image_path(key))
        if image is None:
            self.canvas.set_image(None,[],-1)
            self.status.setText("Ảnh đã bị di chuyển hoặc không đọc được. Nhấn Nạp lại ảnh.")
            return
        self.canvas.set_image(image,self.project.records[key]["masks"],-1)
        self.new_class.blockSignals(True)
        self.new_class.setCurrentIndex(-1)
        self.new_class.blockSignals(False)
        self.refresh_masks()

    def class_chosen(self,index):
        self.canvas.cancel_polygon()
        self.canvas.drawing_class=index if index>=0 else None
        if index>=0:
            self.status.setText(f"Lớp {CLASSES[index]}: nhấp trên ảnh để vẽ, nhấp lại điểm đầu để lưu.")

    def finish_polygon(self, points):
        if len(set(map(tuple,points)))<3 or cv2.contourArea(np.array(points,np.int32))<1:
            self.status.setText("Polygon cần ít nhất 3 điểm khác nhau và có diện tích."); return
        cls=self.new_class.currentIndex()
        if cls<0 or self.key is None: return
        record=self.project.records[self.key]
        record["masks"].append({"points":[p[:] for p in points],"class":cls,"status":"approved","method":"manual","score":None})
        record["processed"]=True
        self.canvas.cancel_polygon()
        self.project.save()
        self.refresh_masks()
        self.masks.setCurrentRow(len(record["masks"])-1)
        self.status.setText(f"Đã lưu mask {CLASSES[cls]}. Có thể vẽ tiếp đối tượng khác ngay.")

    def refresh_masks(self):
        if not self.key:return
        self.masks.blockSignals(True); self.masks.clear()
        for i,m in enumerate(self.project.records[self.key]["masks"]):
            cls=CLASSES[m["class"]] if m.get("class") in range(len(CLASSES)) else "chưa rõ lớp"
            item=QListWidgetItem(f"{i+1:02d}  {cls}" + (" · cũ chưa lưu" if m['status']!='approved' else ""))
            if m.get("class") in range(len(CLASSES)):item.setIcon(class_icon(m["class"]))
            self.masks.addItem(item)
        self.masks.blockSignals(False)
        if self.masks.count(): self.masks.setCurrentRow(0)
        else:self.canvas.selected=-1;self.canvas.update()

    def select_mask(self,row):
        self.canvas.selected=row;self.canvas.update()
        if row>=0 and self.key:
            cls=self.project.records[self.key]["masks"][row].get("class")
            self.classes.blockSignals(True);self.classes.setCurrentIndex(cls if cls is not None else -1);self.classes.blockSignals(False)

    def change_class(self,index):
        row=self.masks.currentRow()
        if row<0 or index<0 or not self.key:return
        m=self.project.records[self.key]["masks"][row];m["class"]=index;m["status"]="approved"
        self.persist();self.refresh_masks();self.masks.setCurrentRow(row)

    def delete_mask(self):
        row=self.masks.currentRow()
        if row<0 or not self.key:return
        choice=QMessageBox.question(self,"Xóa mask", "Xóa mask đang chọn? Ảnh gốc sẽ được giữ nguyên.")
        if choice!=QMessageBox.StandardButton.Yes:return
        self.project.records[self.key]["masks"].pop(row)
        self.project.save();self.refresh_masks();self.canvas.update()

    def persist(self):
        if self.project:self.project.save()

    def export(self):
        if not self.project:return
        try:out=self.project.export(output_root=self.export_root)
        except Exception as exc:QMessageBox.warning(self,"Không xuất được",str(exc));return
        self.status.setText(f"Đã xuất: {out}")

    def closeEvent(self,event):
        self.camera_panel.deactivate()
        event.accept()


if __name__=="__main__":
    app=QApplication(sys.argv)
    window=Window();window.show()
    sys.exit(app.exec())
