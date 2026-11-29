# SPDX-FileCopyrightText: © 2012-2022 Germar Reitze
#
# SPDX-License-Identifier: GPL-2.0-or-later
#
# This file is part of the program "Back In Time" which is released under GNU
# General Public License v2 (GPLv2). See LICENSES directory or go to
# <https://spdx.org/licenses/GPL-2.0-or-later.html>.
import os
import re
import configfile
from config import Config
import logger

# Parsing rsync --info=progress2 output. Option "--humand-readable" need to be
# set.
# Examples:
# 517.38K  26%   14.46MB/s    0:02:36
# 497.84M   4% -449.39kB/s   ??:??:??
# 10,86G  99% 10115,73GB/s    0:00:00 (xfr#326, to-chk=0/388)
# 517.38K  26%   14.46MB/s    0:00:53 (xfr#53, ir-chk=169/452)
# Ask regex101.com to understand details about that pattern.
REX_RSYNC_PROGRESS = re.compile(
    # trash at start
    r'.*?'
    # bytes sent
    r'(\d*(?:[,\.]?\d+)*(?:[KkMGT](?:i?B)?|B)?)\s+'
    # percent done
    r'(\d+)%\s+'
    # speed
    r'(-?\d+(?:[,\.]\d+)*(?:[KkMGT](?:i?B)?|B)/s)\s+'
    # estimated time (or elapsed time, see next group)
    r'([\d\?]+:[\d\?]{2}:[\d\?]{2})'
    # optional suffix, e.g. (xfr#53, to-chk=169/542)
    # optional: Number of files transferred
    r'(?:\s+\(xfr#(\d+), '
    # chk type, current, total
    r'(to|ir)-chk=(\d+)/(\d+)\))?'
)


class ProgressFile(configfile.ConfigFile):

    def __init__(self, cfg, filename=None):
        super(ProgressFile, self).__init__()
        self.config = cfg
        self.filename = filename

        if self.filename is None:
            self.filename = self.config.takeSnapshotProgressFile()

    def save(self):
        return super(ProgressFile, self).save(self.filename)

    def load(self):
        return super(ProgressFile, self).load(self.filename)

    def fileReadable(self):
        return os.access(self.filename, os.R_OK)


def parse_rsync_progress(line: str) -> dict | None:
    """Parse an rsync progress line.

    Only the first line is parsed. Any content after a new line is silently
    ignored without raising an exception.

    Args:
        line: A progress line caught from rsync's stdout.

    Returns:
        A dictionary with results or `None` if the line can not be parsed. The
        fields are:

        - processed (str): Amount of data processed, including data
          transferred or reconstructed using hard links.
        - percent (int): Percentage of processed data.
        - speed (str): Processing speed, not necessarily the actual
          data transfer speed.
        - time (str): Estimated time remaining or elapsed time,
          depending on the rsync version and other circumstances.
        - transferred_n (str | None): Number of files transferred.
          None if the xfr-suffix is missing.
        - to_check_n (str | None): Number of files still to be
          checked or processed. None if the xfr-suffix is missing.
        - to_check_total (str | None): Total number of files to check.
          Discarded for ir-chk because the reported total is only an
          approximation.
    """
    matched = REX_RSYNC_PROGRESS.match(line)

    if not matched:
        return None

    # Allow only "ir-chk" or "to-chk" if xfr-suffix is present.
    # "ir" and "to" would be machted via the regex. IF an xfr suffix is present
    # but no check-type was machted, the line is invalid.
    if '(xfr#' in line and matched.group(5) is None:
        logger.debug(
            f'Reject invalid or unexpected rsync progress line: "{line}"'
        )
        return None

    # if matched.group(6) not in (None, 'to', 'ir'):
    #     return None

    return {
        # amount of data processed (transferred or reconstructed)
        'processed': matched.group(1),
        # processed in %
        'percent': int(matched.group(2)),
        # Process speed (not transfer speed)
        'speed': matched.group(3),
        # Depending on rsync version and other aspects this is can be the
        # estimated time remaining or elapsed time.
        'time': matched.group(4),
        # Number of files transferred
        'transferred_n': int(matched.group(5)) if matched.group(5) else None,
        # Number of files need to be checked
        'to_check_n': int(matched.group(7)) if matched.group(7) else None,
        # Total is reliable for to-chk, not ir-chk
        'to_check_total':
            int(matched.group(8)) if matched.group(6) == 'to' else None
    }


def write_to_progress_file(progress_info: dict,
                           cfg: Config):
    """
    Dev note (2026-11, buhtz): 'Config' will be gone soon.
    """

    pg = ProgressFile(cfg)

    try:
        pg.setStrValue('sent', progress_info['transferred'])
        pg.setIntValue('percent', progress_info['percent'])
        pg.setStrValue('speed', progress_info['speed'])

        # See issue #2666
        # pg.setStrValue('eta', progress_info['time'])

    except KeyError as exc:
        logger.error(
            'Unexpected error while writing rsync progress info to progress '
            f'file "{pg.filename}". Progress info: {progress_info}. '
            f'Exception: {exc}'
        )
        pass

    else:
        pg.save()
