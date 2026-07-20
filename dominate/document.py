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

from . import tags
from . import util

try:
  basestring = basestring
except NameError: # py3
  basestring = str
  unicode = str

class document(tags.html):
    tagname = 'html'

    def __init__(self, title='Dominate', doctype='<!DOCTYPE html>', *a, **kw):
        """
    Creates a new document instance. Accepts `title` and `doctype`
    """
        super(document, self).__init__(*a, **kw)
        self.doctype = doctype

        # Internal state for the title
        self._title = title

        # Build the basic structure: <html><head><title>...</title></head><body>...</body></html>
        self.head = tags.head()
        self.body = tags.body()
        self._title_tag = tags.title(title)
        self.head.add(self._title_tag)

        # Attach head and body to the html root
        super(document, self).add(self.head)
        super(document, self).add(self.body)

    def get_title(self):
        """Return the current document title."""
        return self._title

    def set_title(self, title):
        """Set the document title."""
        self._title = title
        # Try to update the actual <title> tag if possible
        if hasattr(self, '_title_tag') and self._title_tag is not None:
            if hasattr(self._title_tag, 'text'):
                try:
                    self._title_tag.text = title
                except Exception:
                    pass
            elif hasattr(self._title_tag, 'set_text'):
                try:
                    self._title_tag.set_text(title)
                except Exception:
                    pass

    title = property(get_title, set_title)

    def add(self, *args):
        """
    Adding tags to a document appends them to the <body>.
    """
        return self.body.add(*args)

    def _render(self, sb, *args, **kwargs):
        """
    Renders the DOCTYPE and tag tree.
        """
        sb.append(self.doctype)
        super(document, self)._render(sb, *args, **kwargs)

    def __repr__(self):
        """Return a simple representation including the title."""
        return '<document title=%r>' % (self._title,)
