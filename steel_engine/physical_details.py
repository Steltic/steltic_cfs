"""Numbers of repeated details: they come from the design record or the structured selection, never from the builder.

``physical_design.details.<name>`` names the design record of a repeated detail (``record``) and its numbers: screw key,
number, rows, spacing, plate sizes.  A design record may carry the same numbers in its own ``detail`` object; the builder
then reads them from there.  A record that covers several details holds one entry per detail name, for example
``detail: {"edge_ply": {...}, "tie": {...}}``.  Where selection and record state a number they must agree.  A number that
stands in neither place stops the build with the name of the field, and ``require`` lists every missing number of a job in
one message.
"""
import re


class PhysicalDesignError(ValueError):
    pass


def need(d, key, where):
    if not isinstance(d, dict) or d.get(key) is None:
        raise PhysicalDesignError("physical_design: %s needs '%s'" % (where, key))
    return d[key]


def record_index(pkg):
    """Rows of the calculation package by reference '<table>/<id>'."""
    rows = {}
    for table, value in (pkg or {}).items():
        if isinstance(value, list):
            for row in value:
                if isinstance(row, dict) and row.get("id") is not None:
                    rows["%s/%s" % (table, row["id"])] = row
    return rows


class Detail(dict):
    """The numbers of one detail; reading a number that nobody gave stops the build."""

    def __init__(self, name, values, record=None):
        super(Detail, self).__init__(values)
        self.name, self.record = name, record

    def __missing__(self, key):
        raise PhysicalDesignError("physical_design: %s needs '%s': number, rows, spacing and size come from the design record%s" % (
            self.name, key, " " + self.record if self.record else ""))


def inches(d):
    """Printed size of a rod or bolt: 0.625 is "5/8 in."; a diameter that is no 1/16 stays decimal."""
    n = round(float(d) * 16)
    if n < 1 or abs(n / 16.0 - float(d)) > 1e-6:
        return "%g in." % d
    whole, rest = divmod(n, 16); down = 16
    while rest and rest % 2 == 0:
        rest, down = rest // 2, down // 2
    return "%s in." % ("-".join(([str(whole)] if whole else []) + (["%d/%d" % (rest, down)] if rest else [])))


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return a == b
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


class Details(object):
    def __init__(self, pd, pkg):
        self.root = pd.get("details") or {}
        self.records = record_index(pkg)

    def merge(self, name, *selections):
        """Later selections go before earlier ones; the design record named last supplies what they leave out."""
        values = {}
        for sel in selections:
            values.update({k: v for k, v in (sel or {}).items() if v is not None})
        record = values.get("record")
        stated = ((self.records.get(record) or {}).get("detail") if record else None) or {}
        own = stated.get(re.split("[. ]", name)[-1])          # "chord.tie" and "X:S storey 1 strap" end with the name of the detail
        if isinstance(own, dict):                         # the record covers several details, each under its name
            stated = own
        for key, value in stated.items():
            if isinstance(value, dict):                   # numbers of another detail of this record
                continue
            if key in values and not same(values[key], value):
                raise PhysicalDesignError("physical_design: %s has %s = %s, but the design record %s has %s" % (name, key, values[key], record, value))
            values.setdefault(key, value)
        return Detail(name, values, record)

    def get(self, name, local=None):
        """Detail of the whole building, with the numbers of one storey, line or opening in front of it."""
        return self.merge("details." + name, self.root.get(name), local)


def require(items):
    """items: (Detail, fields).  One message with every missing number instead of one message per attempt."""
    missing = {}
    for detail, fields in items:
        row = missing.setdefault((detail.name, detail.record or ""), [])
        row.extend(f for f in fields if detail.get(f) is None and f not in row)
    text = ["%s%s: %s" % (name, " (record %s)" % record if record else "", ", ".join(fields)) for (name, record), fields in sorted(missing.items()) if fields]
    if text:
        raise PhysicalDesignError("physical_design: these numbers are missing in the selections and in the design records: " + "; ".join(text))
