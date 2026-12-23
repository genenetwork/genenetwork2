# Copyright (C) 2022 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac

"TempDataSet class ..."

from .dataset import DataSet

class TempDataSet(DataSet):
    """Temporary user-generated data set"""

    def setup(self):
        self.search_fields = ['name',
                              'description']

        self.display_fields = ['name',
                               'description']

        self.header_fields = ['Name',
                              'Description']

        self.type = 'Temp'

        # Need to double check later how these are used
        self.id = 1
        self.fullname = 'Temporary Storage'
        self.shortname = 'Temp'
