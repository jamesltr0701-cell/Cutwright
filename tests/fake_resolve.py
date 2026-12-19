"""In-memory subset of the Resolve Studio 21.2.1 API. No SDK, project or media."""
from types import SimpleNamespace
from copy import copy
from itertools import count

item_ids = count()


class Clip:
    def __init__(self, src, kind):
        self.identity = src["uid"]
        self.properties = {
            "Online Status": "Online", "Type": kind, "Field Dominance": "Progressive",
            "FPS": float(src["fps"]), "Frames": str(src["frames"]), "Start TC": src["start_tc"],
            "File Path": "/fiction/" + self.identity, "Audio Ch": "2",
        }

    def GetUniqueId(self):
        return self.identity

    def GetMediaId(self):
        return "media-" + self.identity

    def GetClipProperty(self):
        return self.properties.copy()


class Item:
    def __init__(self, request):
        self.identity = f"item-{next(item_ids)}"
        self.media = request["mediaPoolItem"]
        self.links = []
        self.effects = []
        self.fades = {"FadeIn": 0, "FadeOut": 0}
        self.properties = {}
        self.name = request.get("name", "item")
        self.track = ["video" if request["mediaType"] == 1 else "audio", request["trackIndex"]]
        self.start = request["recordFrame"]
        self.source = request["startFrame"]
        self.out = request["endFrame"]
        self.end = self.start + self.out - self.source
        self.enabled, self.speed = True, 100

    def GetUniqueId(self):
        return self.identity

    def GetName(self):
        return self.name

    def GetType(self):
        return self.track[0]

    def GetEffects(self, category):
        return list(self.effects) if category != "fusion" else []

    def GetFusionCompCount(self):
        return 0

    def GetProperties(self):
        return self.properties.copy()

    def GetMarkers(self):
        return {}

    def GetTakesCount(self):
        return 0

    def GetSelectedTakeIndex(self):
        return 0

    def GetFades(self):
        return self.fades.copy()

    def GetSourceAudioChannelMapping(self):
        return "stereo"

    def GetLinkedItems(self):
        return self.links.copy()

    def changed(self, kind, pos):
        self.owner.project.writes.append((kind, self.owner.identity, self.identity, pos))
        if self.owner.project.after_edit:
            self.owner.project.after_edit(self)
        return True

    def SetStart(self, value, precision, linked):
        if linked or precision:
            raise AssertionError("automatic link update or subframe edit")
        self.source += value-self.start
        self.start = value
        return self.changed("start", value)

    def SetEnd(self, value, precision, linked):
        if linked or precision:
            raise AssertionError("automatic link update or subframe edit")
        self.out += value-self.end
        self.end = value
        return self.changed("end", value)

    def SetPosition(self, pos, linked, precision):
        if linked or precision:
            raise AssertionError("automatic link update or subframe edit")
        self.end += pos["startFrame"]-self.start
        self.start = pos["startFrame"]
        return self.changed("move", self.start)

    def GetStart(self, precision):
        return self.start if precision else int(self.start)

    def GetEnd(self, precision):
        return self.end if precision else int(self.end)

    def GetSourceStartFrame(self):
        return self.source

    def GetSourceEndFrame(self):
        return self.out

    def GetMediaPoolItem(self):
        return self.media

    def GetTrackTypeAndIndex(self):
        return self.track

    def GetSpeed(self):
        return {"Percentage": self.speed}

    def GetClipEnabled(self):
        return self.enabled


class Timeline:
    def __init__(self, project, name, tc, identity):
        self.project, self.name, self.tc, self.identity = project, name, tc, identity
        self.tracks = {"video": [[]], "audio": [[]], "subtitle": []}
        self.settings = project.settings.copy()
        self.origin = 86400
        self.mute = False
        self.disabled, self.locked = set(), set()
        self.markers = {}

    def GetUniqueId(self):
        return self.identity

    def GetMediaPoolItem(self):
        return SimpleNamespace(GetUniqueId=lambda: "nested-" + self.identity)

    def GetName(self):
        return self.name

    def GetSettings(self):
        return self.settings

    def GetStartFrame(self):
        return self.origin

    def GetStartTimecode(self):
        return self.tc

    def GetEndFrame(self):
        return max([self.origin] + [it.end for rows in self.tracks.values()
                                    for track in rows for it in track])

    def GetTrackName(self, kind, index):
        return f"{kind} {index}"

    def GetMarkers(self):
        return self.markers.copy()

    def GetItemsByUniqueIds(self, ids):
        items = {it.identity: it for lanes in self.tracks.values() for lane in lanes for it in lane}
        return [items.get(k) for k in ids]

    def DuplicateTimeline(self, name):
        p = self.project
        p.writes.append(("duplicate", self.identity, name))
        new = Timeline(p, name, self.tc, f"timeline-{len(p.versions)+1}")
        new.origin, new.settings, new.markers = self.origin, self.settings.copy(), self.markers.copy()
        new.disabled, new.locked, new.mute = self.disabled.copy(), self.locked.copy(), self.mute
        clones = {}
        for kind, lanes in self.tracks.items():
            new.tracks[kind] = [[] for lane in lanes]
            for lane, output in zip(lanes, new.tracks[kind]):
                for item in lane:
                    clone = copy(item)
                    clone.identity = f"item-{next(item_ids)}"
                    clone.owner = new
                    clone.properties = item.properties.copy()
                    clone.fades = item.fades.copy()
                    clone.effects = item.effects.copy()
                    clones[item] = clone
                    output.append(clone)
        for item, clone in clones.items():
            clone.links = [clones[i] for i in item.links]
        p.versions.append(new)
        p.active = new
        if p.after_duplicate:
            p.after_duplicate(new)
        return new

    def GetItemListInTrack(self, kind, index):
        return self.tracks[kind][index-1].copy()

    def GetTrackCount(self, kind):
        return len(self.tracks[kind])

    def GetIsTrackEnabled(self, kind, index):
        return not self.mute and (kind, index) not in self.disabled

    def GetIsTrackLocked(self, kind, index):
        return (kind, index) in self.locked

    def AddTrack(self, kind, subtype=None):
        self.project.writes.append(("track", self.identity, kind, subtype))
        self.tracks[kind].append([])
        return True


class Pool:
    def __init__(self, project, sources):
        self.project = project
        self.clips = [Clip(src, "Audio" if key == "voice-1" else "Video + Audio")
                      for key, src in sources.items()]
        self.requests = []
        self.after_append = None
        self.bin_id = "selected-bin"

    def GetCurrentFolder(self):
        return SimpleNamespace(GetUniqueId=lambda: self.bin_id)

    def GetRootFolder(self):
        child = SimpleNamespace(GetClipList=lambda: self.clips, GetSubFolderList=lambda: [])
        return SimpleNamespace(GetClipList=lambda: [t.GetMediaPoolItem() for t in self.project.versions],
                               GetSubFolderList=lambda: [child])

    def CreateEmptyTimeline(self, name, tc):
        p = self.project
        p.writes.append(("create", name, tc))
        p.active = Timeline(p, name, tc, f"timeline-{len(p.versions)+1}")
        p.versions.append(p.active)
        return p.active

    def AppendToTimeline(self, requests):
        p = self.project
        request, = requests
        self.requests.append(request)
        kind = {1: "video", 2: "audio"}[request["mediaType"]]
        p.writes.append(("append", p.active.identity, kind))
        item = Item(request)
        item.owner = p.active
        p.active.tracks[kind][request["trackIndex"]-1].append(item)
        if self.after_append:
            self.after_append(item)
        return [item]


class Project:
    def __init__(self, plan):
        self.identity = plan["project_id"]
        self.settings = {"timelineFrameRate": 24, "timelineInterlaceProcessing": "0",
                         "timelineDropFrameTimecode": "0"}
        self.original = Timeline(self, "Original", "01:00:00:00", "original-id")
        self.active, self.versions = self.original, [self.original]
        self.pool = Pool(self, plan["sources"])
        self.writes = []
        self.after_duplicate = self.after_edit = None

    def GetUniqueId(self):
        return self.identity

    def GetSettings(self):
        return self.settings

    def GetMediaPool(self):
        return self.pool

    def GetTimelineCount(self):
        return len(self.versions)

    def GetTimelineByIndex(self, number):
        return self.versions[number-1]

    def GetCurrentTimeline(self):
        return self.active

    def SetCurrentTimeline(self, target):
        self.writes.append(("set", target.identity))
        self.active = target
        return True

    def IsRenderingInProgress(self):
        return False


class Resolve:
    def __init__(self, plan):
        self.project = Project(plan)

    def GetProjectManager(self):
        return SimpleNamespace(GetCurrentProject=lambda: self.project)
