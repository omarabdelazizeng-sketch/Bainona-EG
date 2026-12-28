# -*- coding: utf-8 -*-
"""Tooltip clips follow docs/tooltip-clips.md: file size, picture size, length, no sound, and valid scenes."""

from __future__ import print_function

import json
import os
import struct
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TAB = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab')
SCENES = os.path.join(ROOT, 'dev-scripts', 'tooltip_clips', 'scenes')
BUNDLES = ('.pushbutton', '.smartbutton', '.pulldown', '.splitbutton', '.splitpushbutton')
MAX_BYTES = 250 * 1024
MAX_CAPTION = 45


def boxes(data):
    """(name, content) of each box of an .mp4, one level."""
    at = 0
    while at + 8 <= len(data):
        size, name = struct.unpack('>I4s', data[at:at + 8])
        head = 8
        if size == 1:
            size, head = struct.unpack('>Q', data[at + 8:at + 16])[0], 16
        elif size == 0:
            size = len(data) - at
        if size < head:
            raise ValueError('broken .mp4')
        yield name.decode('latin-1'), data[at + head:at + size]
        at += size


def read_clip(data):
    """{'seconds', 'size', 'sound'} from the .mp4 header."""
    found = {'seconds': 0.0, 'size': None, 'sound': False}
    for name, moov in boxes(data):
        if name != 'moov':
            continue
        for part, body in boxes(moov):
            if part == 'mvhd':
                scale, length = struct.unpack('>IQ', body[20:32]) if body[0:1] == b'\x01' \
                    else struct.unpack('>II', body[12:20])
                found['seconds'] = length / float(scale)
            elif part == 'trak':
                inner = dict(boxes(body))
                kind = dict(boxes(inner['mdia']))['hdlr'][8:12]
                if kind == b'soun':
                    found['sound'] = True
                elif kind == b'vide':
                    found['size'] = tuple(v >> 16 for v in struct.unpack('>II', inner['tkhd'][-8:]))
    return found


def clips():
    return [os.path.join(folder, name) for folder, _, names in os.walk(TAB)
            for name in names if name.lower().startswith('tooltip.')]


def scene_problems(scene):
    """What is wrong with a scene, as a list of texts."""
    bad = []
    ids = [i.get('id') for i in scene['items']]
    seen = set()
    for item in scene['items']:
        if not item.get('id') or item['id'] in seen:
            bad.append('item without its own id: {0}'.format(item.get('id')))
        if item.get('like') and item['like'] not in seen:
            bad.append('{0}: "like" must name an earlier item'.format(item.get('id')))
        seen.add(item.get('id'))
        if item.get('xaml') and not os.path.isfile(os.path.join(ROOT, scene['button'], item['xaml'])):
            bad.append('{0}: no such window {1}'.format(item['id'], item['xaml']))
    for step in scene['steps']:
        caption = step.get('caption', '')
        if not caption or len(caption) > MAX_CAPTION:
            bad.append('caption must be 1 to {0} characters: "{1}"'.format(MAX_CAPTION, caption))
        target = step.get('target')
        names = step.get('show', []) + step.get('hide', []) + ([target['in']] if isinstance(target, dict) else [])
        bad.extend('"{0}": no item {1}'.format(caption, n) for n in names if n not in ids)
    if not scene['steps'][0].get('caption', '').startswith('1. Click '):
        bad.append('the first caption is "1. Click <button>"')
    return bad


class TooltipClips(unittest.TestCase):

    def test_clips(self):
        found = clips()
        self.assertTrue(found, 'no clip found: is the path right?')
        for path in found:
            where = os.path.relpath(path, ROOT)
            self.assertEqual(os.path.basename(path), 'tooltip.mp4', where)
            self.assertTrue(os.path.dirname(path).endswith(BUNDLES), where + ' is not in a button folder')
            with open(path, 'rb') as fh:
                data = fh.read()
            self.assertLessEqual(len(data), MAX_BYTES, where + ' is over 250 KB')
            clip = read_clip(data)
            self.assertEqual(clip['size'], (640, 400), where)
            self.assertFalse(clip['sound'], where + ' has sound')
            self.assertTrue(5.9 <= clip['seconds'] <= 12.1, '{0} lasts {1:.1f} s'.format(where, clip['seconds']))

    def test_scenes(self):
        names = [n for n in os.listdir(SCENES) if n.endswith('.json')]
        self.assertTrue(names)
        for name in names:
            with open(os.path.join(SCENES, name), encoding='utf-8') as fh:
                scene = json.load(fh)
            self.assertEqual(scene_problems(scene), [], name)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, scene['button'], 'tooltip.mp4')),
                            name + ': its button has no tooltip.mp4')

    def test_problems_are_found(self):
        scene = {'button': 'x', 'items': [{'id': 'a', 'like': 'b'}, {'id': 'a'}],
                 'steps': [{'caption': 'Go', 'show': ['zz']}, {'caption': 'x' * 46}]}
        self.assertEqual(len(scene_problems(scene)), 5)


if __name__ == '__main__':
    unittest.main()
