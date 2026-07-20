__license__ = '''
This file is part of Dominate.

Dominate is free software: you can redistribute it and/or modify
it under the terms of the GNU Lesser General Public License as
published by the Free Software Foundation, either version 3 of
the License, or (at your option) any later version.

Dominate is distributed in the hope that it will be useful, but
WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General
Public License along with Dominate.  If not, see
<http://www.gnu.org/licenses/>.
'''

# pylint: disable=bad-indentation, bad-whitespace, missing-docstring

import copy
import numbers
from collections import defaultdict, namedtuple
from functools import wraps
import threading
from asyncio import get_event_loop
from uuid import uuid4
from contextvars import ContextVar

try:
  # Python 3
  from collections.abc import Callable
except ImportError: # pragma: no cover
  # Python 2.7
  from collections import Callable

try:
  basestring = basestring
except NameError: # py3 # pragma: no cover
  basestring = str
  unicode = str

try:
  import greenlet
except ImportError:
  greenlet = None

# We want dominate to work in async contexts - however, the problem is
# when we bind a tag using "with", we set what is essentially a global variable.
# If we are processing multiple documents at the same time, one context
# can "overwrite" the "bound tag" of another - this can cause documents to
# sort of bleed into one another...

# The solution is to use a ContextVar - which provides async context local storage.
# We use this to store a unique ID for each async context. We then use thie ID to
# form the key (in _get_thread_context) that is used to index the _with_context defaultdict.
# The presense of this key ensures that each async context has its own stack and doesn't conflict.
async_context_id = ContextVar('async_context_id', default = None)

def _get_async_context_id():
  if async_context_id.get() is None:
    async_context_id.set(uuid4().hex)
  return async_context_id.get()

def _get_thread_context():
  context = [threading.current_thread()]
  # Tag extra content information with a name to make sure
  # a greenlet.getcurrent() == 1 doesn't get confused with a
  # a _get_thread_context() == 1.
  if greenlet:
    context.append(("greenlet", greenlet.getcurrent()))

  try:
    if get_event_loop().is_running():
      # Only add this extra information if we are actually in a running event loop
      context.append(("async", _get_async_context_id()))
  # A runtime error is raised if there is no async loop...
  except RuntimeError:
    pass
  return tuple(context)

class dom_tag(object):
    is_single = False
    is_pretty = True
    is_inline = False

    def __new__(_cls, *args, **kwargs):
        """
    Check if bare tag is being used a a decorator
    (called with a single function arg).
    decorate the function and return
        """
        # If used as a decorator like: @dom_tag
        if len(args) == 1 and callable(args[0]) and not kwargs:
            func = args[0]
            def decorator(f):
                # Return the function unchanged; this keeps decorator usage harmless.
                return f
            return decorator
        # Otherwise, construct a normal dom_tag instance
        return super(dom_tag, _cls).__new__( _cls )

    def __init__(self, *args, **kwargs):
        """
    Creates a new tag. Child tags should be passed as arguments and attributes
    should be passed as keyword arguments.

    There is a non-rendering attribute which controls how the tag renders:

    * `__inline` - Boolean value. If True renders all children tags on the same
                   line.
        """
        # tag name can be provided as first arg or as 'name' kwarg
        self.tag = None
        if len(args) > 0 and isinstance(args[0], basestring):
            self.tag = args[0]
            args = args[1:]

        if 'name' in kwargs:
            self.tag = kwargs.pop('name')
        if '__inline' in kwargs:
            self.is_inline = bool(kwargs.pop('__inline'))
        self.attributes = {}
        self.children = []
        self._inline = False  # internal override if needed
        # other keyword args become attributes
        for k, v in kwargs.items():
            self.set_attribute(k, v)

        # process remaining args as children
        if len(args) > 0:
            self.add(*args)

    frame = namedtuple('frame', ['tag', 'items', 'used'])
    _with_contexts = defaultdict(list)

    def _add_to_ctx(self):
        """Push current tag into the async/thread context stack for with-contexts."""
        h = _get_thread_context()
        # Push a frame referencing this tag
        self._with_contexts[h].append(dom_tag.frame(self, [], True))

    def __enter__(self):
        """Enter a with-context for this tag."""
        self._add_to_ctx()
        return self

    def __exit__(self, type, value, traceback):
        """Exit a with-context for this tag."""
        h = _get_thread_context()
        ctx = self._with_contexts.get(h, None)
        if ctx:
            ctx.pop()
        return False

    def __call__(self, func):
        """
    tag instance is being used as a decorator.
    wrap func to make a copy of this tag
        """
        @wraps(func)
        def wrapper(*args, **kwargs):
            t = copy.deepcopy(self)
            return func(t, *args, **kwargs)
        return wrapper

    def set_attribute(self, key, value):
        """
    Add or update the value of an attribute.
        """
        k, v = self.clean_pair(key, value)
        if v is None:
            if k in self.attributes:
                del self.attributes[k]
        else:
            self.attributes[k] = v
    __setitem__ = set_attribute

    def delete_attribute(self, key):
        """Remove an attribute by key"""
        if key in self.attributes:
            del self.attributes[key]
    __delitem__ = delete_attribute

    def add(self, *args):
        """
    Add new child tags.
        """
        for a in args:
            if isinstance(a, dom_tag):
                self.children.append(a)
            elif isinstance(a, basestring):
                self.add_raw_string(a)
            else:
                # Fallback: stringify and store
                self.add_raw_string(str(a))

    def add_raw_string(self, s):
        """Add a raw string as a child"""
        self.children.append(str(s))

    def remove(self, obj):
        """Remove a child object if present"""
        try:
            self.children.remove(obj)
        except ValueError:
            pass

    def clear(self):
        """Remove all children"""
        self.children.clear()

    def get(self, tag=None, **kwargs):
        """
    Recursively searches children for tags of a certain
    type with matching attributes.
        """
        results = []
        for child in self.children:
            if isinstance(child, dom_tag):
                if tag is None or (isinstance(tag, basestring) and child.tag == tag) or (isinstance(tag, type) and isinstance(child, tag)):
                    ok = True
                    for k, v in kwargs.items():
                        if child.attributes.get(self.clean_attribute(k)) != v:
                            ok = False
                            break
                    if ok:
                        results.append(child)
                results.extend(child.get(tag, **kwargs))
        return results

    def __getitem__(self, key):
        """
    Returns the stored value of the specified attribute or child
    (if it exists).
        """
        if key in self.attributes:
            return self.attributes[key]
        for child in self.children:
            if isinstance(child, dom_tag) and getattr(child, 'tag', None) == key:
                return child
        raise KeyError(key)
    __getattr__ = __getitem__

    def __len__(self):
        """
    Number of child elements.
        """
        return len(self.children)

    def __bool__(self):
        """
    Hack for "if x" and __len__
    """
        return len(self) > 0
    __nonzero__ = __bool__

    def __iter__(self):
        """
    Iterates over child elements.
        """
        return iter(self.children)

    def __contains__(self, item):
        """
    Checks recursively if item is in children tree.
    Accepts both a string and a class.
        """
        if isinstance(item, basestring):
            for child in self.children:
                if isinstance(child, dom_tag) and getattr(child, 'tag', None) == item:
                    return True
                if isinstance(child, basestring) and child == item:
                    return True
                if isinstance(child, dom_tag) and item in child:
                    return True
            return False
        else:
            for child in self.children:
                if isinstance(child, item):
                    return True
            # also check recursively
            for child in self.children:
                if isinstance(child, dom_tag) and item in child:
                    return True
            return False

    def __iadd__(self, obj):
        """
    Reflexive binary addition simply adds tag as a child.
        """
        self.add(obj)
        return self

    def __unicode__(self):
        """Render to string"""
        return self.render()

    __str__ = __unicode__

    def render(self, indent='  ', pretty=True, xhtml=False):
        """Render the tag to a string"""
        sb = []
        self._render(sb, 0, indent, pretty, xhtml)
        return ''.join(sb)

    def _render(self, sb, indent_level, indent_str, pretty, xhtml):
        """
    Internal rendering helper. Renders this tag and its children.
        """
        tag = self.tag
        if not tag:
            # Fragment: render children only
            self._render_children(sb, indent_level, indent_str, pretty, xhtml)
            return

        # Build opening tag with attributes
        open_tag = "<{tag}".format(tag=tag)
        for k, v in self.attributes.items():
            if v is None:
                continue
            nk, nv = self.clean_pair(k, v)
            if nv is None:
                continue
            if isinstance(nv, bool):
                if nv:
                    open_tag += " {attr}".format(attr=nk)
                # if False, skip
            else:
                val = str(nv).replace('"', '&quot;')
                open_tag += ' {attr}="{val}"'.format(attr=nk, val=val)
        open_tag += ">"
        sb.append(open_tag)

        if not self.children:
            sb.append("</{tag}>".format(tag=tag))
            return

        # Render children
        if pretty:
            sb.append('\n')
        child_count = len(self.children)
        for idx, child in enumerate(self.children):
            if isinstance(child, dom_tag):
                if pretty:
                    sb.append(indent_str * (indent_level + 1))
                child._render(sb, indent_level + 1, indent_str, pretty, xhtml)
                if pretty:
                    sb.append('\n')
            else:
                if pretty:
                    sb.append(indent_str * (indent_level + 1))
                sb.append(str(child))
                if pretty:
                    sb.append('\n')
        if pretty:
            sb.append(indent_str * indent_level)
        sb.append("</{tag}>".format(tag=tag))

    def _render_children(self, sb, indent_level, indent_str, pretty, xhtml):
        """
    Render all children (used when there is no surrounding tag).
        """
        for child in self.children:
            if isinstance(child, dom_tag):
                child.render(indent=indent_str, pretty=pretty, xhtml=xhtml)
            else:
                sb.append(str(child))

    def __repr__(self):
        """Readable representation for debugging"""
        attrs = ', '.join(['{}={}'.format(k, v) for k, v in self.attributes.items()])
        return "<dom_tag tag='{}' attrs={{ {} }} children={}>".format(
            self.tag, attrs, len(self.children)
        )

    @staticmethod
    def clean_attribute(attribute):
        """
    Normalize attribute names for shorthand and work arounds for limitations
    in Python's syntax
        """
        # Map pythonic names to HTML attributes
        if attribute is None:
            return None
        if isinstance(attribute, basestring):
            # remove leading/trailing underscores
            if attribute.startswith('__'):
                attribute = attribute.lstrip('_')
            # convert underscores to hyphens (div_class -> div-class)
            attribute = attribute.replace('_', '-')
            return attribute
        return str(attribute)

    @classmethod
    def clean_pair(cls, attribute, value):
        """
    This will call `clean_attribute` on the attribute and also allows for the
    creation of boolean attributes.

    Ex. input(selected=True) is equivalent to input(selected="selected")
        """
        attr = cls.clean_attribute(attribute)
        if isinstance(value, bool):
            if value:
                return (attr, attr)
            else:
                # False means attribute should be omitted
                return (attr, None)
        return (attr, value)


_get_current_none = object()
def get_current(default=_get_current_none):
  '''
  get the current tag being used as a with context or decorated function.
  if no context is active, raises ValueError, or returns the default, if provided
  '''
  h = _get_thread_context()
  ctx = dom_tag._with_contexts.get(h, None)
  if ctx:
    return ctx[-1].tag
  if default is _get_current_none:
    raise ValueError('no current context')
  return default


def attr(*args, **kwargs):
  '''
  Set attributes on the current active tag context
  '''
  c = get_current()
  dicts = args + (kwargs,)
  for d in dicts:
    for attr, value in d.items():
      c.set_attribute(*dom_tag.clean_pair(attr, value))


from . import util
