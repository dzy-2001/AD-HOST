"""Qt application composition root; show startup art before heavy UI imports."""
import os
os.environ['QT_API']='pyqt6'
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QSettings
from .models.calibration import ProbeCalibration,DEFAULT_CALIBRATION
from .resources import set_windows_app_id
from .views.widgets.branding import application_icon,StartupSplash


def create_application(argv=None,*,show_splash=False,preferences=None):
    if QApplication.instance() is None:set_windows_app_id()
    app=QApplication.instance() or QApplication(argv or [])
    app.setApplicationName('AD-HOST');app.setOrganizationName('AD-HOST');app.setWindowIcon(application_icon())
    splash=StartupSplash(app) if show_splash else None
    try:
        from .views.widgets.theme import apply_theme
        from .views.main_window import MainWindow
        from .controllers.acquisition_controller import AcquisitionController
        apply_theme(app)
        calibration=DEFAULT_CALIBRATION
        if preferences is not None:
            try:calibration=ProbeCalibration(float(preferences.value('probe/voltage',5000)),float(preferences.value('probe/current',40)))
            except (TypeError,ValueError):pass
        window=MainWindow(calibration);controller=AcquisitionController(window,preferences)
        window.controller=controller;window.startup_splash=splash
        return app,window,controller
    except BaseException:
        if splash:splash.close()
        raise


def main():
    import sys
    app,window,controller=create_application(sys.argv,show_splash=True,preferences=QSettings("AD-HOST","AD-HOST"))
    window.show();app.processEvents()
    window.startup_splash.finish(window)
    return app.exec()
