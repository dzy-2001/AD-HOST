"""Load the shared standard; all visual rules live in styles.py.

Common controls are owned by styles.GLOBAL_STYLE. Do not override their
indicators, colors or states here. QtAwesome supplies action icons only.
"""
import qtawesome as qta
from .styles import GLOBAL_STYLE,NORD4,NORD10,STATUS_COLORS


def icon(name):
    return qta.icon('fa5s.'+name,color=NORD10,color_disabled=NORD4)


def status_icon(color):
    return qta.icon('fa5s.circle',color=STATUS_COLORS[color])


def apply_theme(app):
    # Match the reference application: keep the platform default base style.
    app.setStyleSheet(GLOBAL_STYLE)
