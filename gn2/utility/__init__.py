# Copyright (C) 2012 Lei Yan
# Copyright (C) 2012 Robert W. Williams
# Copyright (C) 2012-2013 Sam Ockman
# Copyright (C) 2012 Zachary A. Sloan
# Copyright (C) 2016 Pjotr Prins
# Copyright (C) 2020-2021 Bonface Munyoki
# Copyright (C) 2023 Arun Isaac

from pprint import pformat as pf

# Todo: Move these out of __init__


class Bunch:
    """Like a dictionary but using object notation"""

    def __init__(self, **kw):
        self.__dict__ = kw

    def __repr__(self):
        return pf(self.__dict__)


class Struct:
    '''The recursive class for building and representing objects with.

    From https://stackoverflow.com/a/6573827/1175849

    '''

    def __init__(self, obj):
        for k, v in list(obj.items()):
            if isinstance(v, dict):
                setattr(self, k, Struct(v))
            else:
                setattr(self, k, v)

    def __getitem__(self, val):
        return self.__dict__[val]

    def __repr__(self):
        return '{%s}' % str(', '.join('%s : %s' % (k, repr(v)) for
                                      (k, v) in list(self.__dict__.items())))
