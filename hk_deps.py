"""Everything the app code imports, listed here so the .exe build includes it.

The app code itself is not frozen into Hearthkeep.exe (it ships as plain files so it can
be updated), so the build can't see what it imports. If a future update starts using a
new standard library module, add it here and raise LAUNCHER_VERSION in Hearthkeep.py.
"""
# ruff: noqa: F401
import base64
import collections
import ctypes
import dataclasses
import email
import functools
import hashlib
import html
import http.server
import importlib
import io
import json
import mimetypes
import os
import pathlib
import random
import re
import secrets
import shutil
import socket
import ssl
import string
import struct
import subprocess
import tempfile
import threading
import time
import traceback
import typing
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
import zlib

try:
    import ctypes.wintypes
    import winreg
except ImportError:
    pass
try:
    import tkinter
    import tkinter.filedialog
except ImportError:
    pass
try:
    import webview
except ImportError:
    pass
