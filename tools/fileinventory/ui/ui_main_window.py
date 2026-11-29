# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'main_windowyNyQSv.ui'
##
## Created by: Qt User Interface Compiler version 6.10.2
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMenuBar, QProgressBar, QPushButton,
    QRadioButton, QSizePolicy, QStatusBar, QTableView,
    QVBoxLayout, QWidget)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(1120, 889)
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.centralwidget.setStyleSheet(u"background-color: #1A1A1A;")
        self.verticalLayout_2 = QVBoxLayout(self.centralwidget)
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.widget = QWidget(self.centralwidget)
        self.widget.setObjectName(u"widget")
        self.widget.setStyleSheet(u"background-color: #1A1A1A;")
        self.verticalLayout_3 = QVBoxLayout(self.widget)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.verticalLayout_3.setContentsMargins(-1, 3, -1, 3)
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.label = QLabel(self.widget)
        self.label.setObjectName(u"label")
        font = QFont()
        font.setPointSize(32)
        font.setBold(True)
        self.label.setFont(font)
        self.label.setStyleSheet(u"")
        self.label.setMargin(4)

        self.horizontalLayout.addWidget(self.label)


        self.verticalLayout_3.addLayout(self.horizontalLayout)

        self.groupBox_2 = QGroupBox(self.widget)
        self.groupBox_2.setObjectName(u"groupBox_2")
        self.verticalLayout_4 = QVBoxLayout(self.groupBox_2)
        self.verticalLayout_4.setObjectName(u"verticalLayout_4")
        self.verticalLayout_4.setContentsMargins(3, 1, -1, 3)
        self.horizontalLayout_2 = QHBoxLayout()
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.label_src_dir = QLabel(self.groupBox_2)
        self.label_src_dir.setObjectName(u"label_src_dir")
        font1 = QFont()
        font1.setPointSize(10)
        self.label_src_dir.setFont(font1)

        self.horizontalLayout_2.addWidget(self.label_src_dir)

        self.line_edit_source_directory = QLineEdit(self.groupBox_2)
        self.line_edit_source_directory.setObjectName(u"line_edit_source_directory")
        self.line_edit_source_directory.setFont(font1)
        self.line_edit_source_directory.setStyleSheet(u"background-color: #3e3f43;")

        self.horizontalLayout_2.addWidget(self.line_edit_source_directory)

        self.button_browse = QPushButton(self.groupBox_2)
        self.button_browse.setObjectName(u"button_browse")
        self.button_browse.setFont(font1)
        self.button_browse.setStyleSheet(u"QPushButton {\n"
"		background-color: #2280EC;\n"
"    }\n"
"\n"
"QPushButton::hover {\n"
"        background-color: #1268CA;\n"
"    }\n"
"\n"
"QPushButton::pressed {\n"
"        background-color: #1059AD;\n"
"    }")

        self.horizontalLayout_2.addWidget(self.button_browse)


        self.verticalLayout_4.addLayout(self.horizontalLayout_2)

        self.horizontalLayout_4 = QHBoxLayout()
        self.horizontalLayout_4.setObjectName(u"horizontalLayout_4")
        self.label_file_filter = QLabel(self.groupBox_2)
        self.label_file_filter.setObjectName(u"label_file_filter")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.label_file_filter.sizePolicy().hasHeightForWidth())
        self.label_file_filter.setSizePolicy(sizePolicy)
        self.label_file_filter.setMinimumSize(QSize(98, 0))
        self.label_file_filter.setFont(font1)

        self.horizontalLayout_4.addWidget(self.label_file_filter)

        self.line_edit_file_filter = QLineEdit(self.groupBox_2)
        self.line_edit_file_filter.setObjectName(u"line_edit_file_filter")
        sizePolicy1 = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        sizePolicy1.setHorizontalStretch(0)
        sizePolicy1.setVerticalStretch(0)
        sizePolicy1.setHeightForWidth(self.line_edit_file_filter.sizePolicy().hasHeightForWidth())
        self.line_edit_file_filter.setSizePolicy(sizePolicy1)
        self.line_edit_file_filter.setFont(font1)
        self.line_edit_file_filter.setStyleSheet(u"background-color: #3e3f43;")

        self.horizontalLayout_4.addWidget(self.line_edit_file_filter)

        self.checkBox = QCheckBox(self.groupBox_2)
        self.checkBox.setObjectName(u"checkBox")
        self.checkBox.setFont(font1)
        self.checkBox.setStyleSheet(u"QCheckBox::indicator:checked {\n"
"	background-color: #1767E8;\n"
"	border-radius: 4px;\n"
"}")

        self.horizontalLayout_4.addWidget(self.checkBox)

        self.button_visualise = QPushButton(self.groupBox_2)
        self.button_visualise.setObjectName(u"button_visualise")
        self.button_visualise.setFont(font1)
        self.button_visualise.setStyleSheet(u"QPushButton {\n"
"		background-color: #1767E8;\n"
"    }\n"
"\n"
"QPushButton::hover {\n"
"        background-color: #1559C6;\n"
"    }\n"
"\n"
"QPushButton::pressed {\n"
"        background-color: #1249A1;\n"
"    }")

        self.horizontalLayout_4.addWidget(self.button_visualise)


        self.verticalLayout_4.addLayout(self.horizontalLayout_4)


        self.verticalLayout_3.addWidget(self.groupBox_2)


        self.verticalLayout_2.addWidget(self.widget)

        self.line = QFrame(self.centralwidget)
        self.line.setObjectName(u"line")
        self.line.setStyleSheet(u"background-color: #3e3f43;")
        self.line.setLineWidth(1)
        self.line.setMidLineWidth(0)
        self.line.setFrameShape(QFrame.Shape.HLine)
        self.line.setFrameShadow(QFrame.Shadow.Sunken)

        self.verticalLayout_2.addWidget(self.line)

        self.widget_2 = QWidget(self.centralwidget)
        self.widget_2.setObjectName(u"widget_2")
        self.widget_2.setStyleSheet(u"background-color: #1A1A1A;")
        self.verticalLayout_5 = QVBoxLayout(self.widget_2)
        self.verticalLayout_5.setObjectName(u"verticalLayout_5")
        self.verticalLayout_5.setContentsMargins(-1, 3, -1, 3)
        self.groupBox = QGroupBox(self.widget_2)
        self.groupBox.setObjectName(u"groupBox")
        self.verticalLayout = QVBoxLayout(self.groupBox)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.table_view = QTableView(self.groupBox)
        self.table_view.setObjectName(u"table_view")
        font2 = QFont()
        font2.setPointSize(9)
        self.table_view.setFont(font2)
        self.table_view.setStyleSheet(u"background-color: #2d2d2d;")
        self.table_view.setFrameShape(QFrame.Shape.StyledPanel)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSortingEnabled(True)
        self.table_view.horizontalHeader().setCascadingSectionResizes(False)
        self.table_view.horizontalHeader().setStretchLastSection(False)
        self.table_view.verticalHeader().setVisible(True)
        self.table_view.verticalHeader().setProperty(u"showSortIndicator", False)
        self.table_view.verticalHeader().setStretchLastSection(False)

        self.verticalLayout.addWidget(self.table_view)

        self.horizontalLayout_5 = QHBoxLayout()
        self.horizontalLayout_5.setObjectName(u"horizontalLayout_5")
        self.label_2 = QLabel(self.groupBox)
        self.label_2.setObjectName(u"label_2")
        sizePolicy2 = QSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        sizePolicy2.setHorizontalStretch(0)
        sizePolicy2.setVerticalStretch(0)
        sizePolicy2.setHeightForWidth(self.label_2.sizePolicy().hasHeightForWidth())
        self.label_2.setSizePolicy(sizePolicy2)
        self.label_2.setFont(font1)

        self.horizontalLayout_5.addWidget(self.label_2)

        self.radio_button_csv = QRadioButton(self.groupBox)
        self.radio_button_csv.setObjectName(u"radio_button_csv")
        sizePolicy3 = QSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        sizePolicy3.setHorizontalStretch(0)
        sizePolicy3.setVerticalStretch(0)
        sizePolicy3.setHeightForWidth(self.radio_button_csv.sizePolicy().hasHeightForWidth())
        self.radio_button_csv.setSizePolicy(sizePolicy3)
        self.radio_button_csv.setFont(font1)
        self.radio_button_csv.setStyleSheet(u"QRadioButton::indicator::checked {\n"
"	background-color: #1767E8;\n"
"	border-radius: 7px;\n"
"}")
        self.radio_button_csv.setChecked(True)

        self.horizontalLayout_5.addWidget(self.radio_button_csv)

        self.line_3 = QFrame(self.groupBox)
        self.line_3.setObjectName(u"line_3")
        self.line_3.setStyleSheet(u"background-color: #3e3f43;")
        self.line_3.setFrameShape(QFrame.Shape.VLine)
        self.line_3.setFrameShadow(QFrame.Shadow.Sunken)

        self.horizontalLayout_5.addWidget(self.line_3)

        self.radio_button_excel = QRadioButton(self.groupBox)
        self.radio_button_excel.setObjectName(u"radio_button_excel")
        sizePolicy3.setHeightForWidth(self.radio_button_excel.sizePolicy().hasHeightForWidth())
        self.radio_button_excel.setSizePolicy(sizePolicy3)
        self.radio_button_excel.setFont(font1)
        self.radio_button_excel.setStyleSheet(u"QRadioButton::indicator::checked {\n"
"	background-color: #1767E8;\n"
"	border-radius: 7px;\n"
"}")

        self.horizontalLayout_5.addWidget(self.radio_button_excel)

        self.line_4 = QFrame(self.groupBox)
        self.line_4.setObjectName(u"line_4")
        self.line_4.setStyleSheet(u"background-color: #3e3f43;")
        self.line_4.setFrameShape(QFrame.Shape.VLine)
        self.line_4.setFrameShadow(QFrame.Shadow.Sunken)

        self.horizontalLayout_5.addWidget(self.line_4)

        self.button_export_data = QPushButton(self.groupBox)
        self.button_export_data.setObjectName(u"button_export_data")
        self.button_export_data.setFont(font1)
        self.button_export_data.setStyleSheet(u"QPushButton {\n"
"		background-color: #1767E8;\n"
"    }\n"
"\n"
"QPushButton::hover {\n"
"        background-color: #1559C6;\n"
"    }\n"
"\n"
"QPushButton::pressed {\n"
"        background-color: #1249A1;\n"
"    }")

        self.horizontalLayout_5.addWidget(self.button_export_data)


        self.verticalLayout.addLayout(self.horizontalLayout_5)


        self.verticalLayout_5.addWidget(self.groupBox)

        self.line_2 = QFrame(self.widget_2)
        self.line_2.setObjectName(u"line_2")
        self.line_2.setStyleSheet(u"background-color: #3e3f43;")
        self.line_2.setFrameShape(QFrame.Shape.HLine)
        self.line_2.setFrameShadow(QFrame.Shadow.Sunken)

        self.verticalLayout_5.addWidget(self.line_2)

        self.progress_bar = QProgressBar(self.widget_2)
        self.progress_bar.setObjectName(u"progress_bar")
        font3 = QFont()
        font3.setPointSize(10)
        font3.setBold(True)
        self.progress_bar.setFont(font3)
        self.progress_bar.setStyleSheet(u"    QProgressBar {\n"
"        border: 1px solid #2d2d2d;\n"
"        border-radius: 5px;\n"
"        text-align: center;\n"
"		background-color: #3e3f43;\n"
"    }\n"
"    QProgressBar::chunk {\n"
"        background-color: #2280EC;\n"
"        border-radius: 5px;\n"
"    }")
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)

        self.verticalLayout_5.addWidget(self.progress_bar)


        self.verticalLayout_2.addWidget(self.widget_2)

        MainWindow.setCentralWidget(self.centralwidget)
        self.menubar = QMenuBar(MainWindow)
        self.menubar.setObjectName(u"menubar")
        self.menubar.setGeometry(QRect(0, 0, 1120, 33))
        MainWindow.setMenuBar(self.menubar)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        MainWindow.setStatusBar(self.statusbar)

        self.retranslateUi(MainWindow)

        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"MainWindow", None))
        self.label.setText(QCoreApplication.translate("MainWindow", u"FileInventory: Visualise any directory you pleb!", None))
        self.groupBox_2.setTitle(QCoreApplication.translate("MainWindow", u"Main", None))
        self.label_src_dir.setText(QCoreApplication.translate("MainWindow", u"Source Directory:", None))
        self.button_browse.setText(QCoreApplication.translate("MainWindow", u"Browse", None))
        self.label_file_filter.setText(QCoreApplication.translate("MainWindow", u"File Filter:", None))
        self.checkBox.setText(QCoreApplication.translate("MainWindow", u"Recursive Search (Also search subdirectories in source directory)", None))
        self.button_visualise.setText(QCoreApplication.translate("MainWindow", u"Visualise", None))
        self.groupBox.setTitle(QCoreApplication.translate("MainWindow", u"Table View", None))
        self.label_2.setText(QCoreApplication.translate("MainWindow", u"Export data as:", None))
        self.radio_button_csv.setText(QCoreApplication.translate("MainWindow", u"CSV", None))
        self.radio_button_excel.setText(QCoreApplication.translate("MainWindow", u"Excel", None))
        self.button_export_data.setText(QCoreApplication.translate("MainWindow", u"Export Data", None))
    # retranslateUi

