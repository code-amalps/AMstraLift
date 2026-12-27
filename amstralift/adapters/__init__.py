"""Ecosystem adapters for package and framework upgrades."""

from amstralift.adapters.angular import AngularAdapter
from amstralift.adapters.base import BaseAdapter
from amstralift.adapters.dotnet import DotNetAdapter
from amstralift.adapters.go import GoAdapter
from amstralift.adapters.java import JavaAdapter
from amstralift.adapters.nodejs import NodejsAdapter
from amstralift.adapters.php import PhpAdapter
from amstralift.adapters.python import PythonAdapter
from amstralift.adapters.react import ReactAdapter
from amstralift.adapters.ruby import RubyAdapter
from amstralift.adapters.rust import RustAdapter

__all__ = [
    "AngularAdapter",
    "BaseAdapter",
    "DotNetAdapter",
    "GoAdapter",
    "JavaAdapter",
    "NodejsAdapter",
    "PhpAdapter",
    "PythonAdapter",
    "ReactAdapter",
    "RubyAdapter",
    "RustAdapter",
]
