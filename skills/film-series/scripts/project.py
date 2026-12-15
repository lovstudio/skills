"""Run inside Blender 4.5 with --python-exit-code 1, or with a bpy Python."""
from pathlib import Path
import json
import sys
import bpy

folder=Path(sys.argv[-1]).resolve()
out=folder/'edit.blend'
if out.exists():
    raise FileExistsError(out.name)
d=json.loads((folder/'edit.json').read_text(encoding='utf8'))
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
s.name=d['story']['title'][:24]
s.frame_end=n=d['frames']
s.render.fps=24
s.render.resolution_x=d['format']['width']
s.render.resolution_y=s.render.resolution_x*5//12
s.render.resolution_percentage=100
s.view_settings.view_transform='Standard'
s.sync_mode='AUDIO_SYNC'
s.render.use_sequencer=True
s.render.filepath='//review/frame_'
seq=s.sequence_editor_create()
movie=folder/'master.mp4'
cuts=[dict(label='Cover',at=0,frames=1)]+d['shots']
for i,shot in enumerate(cuts):
    label='%03d %s'%(i,shot['label'])
    strip=seq.strips.new_movie(label,str(movie),1,1)
    if strip.frame_duration!=n:
        raise ValueError('Master duration')
    strip.frame_offset_start=shot['at']
    strip.frame_offset_end=n-shot['at']-shot['frames']
    strip.filepath='//master.mp4'
    s.timeline_markers.new(label,frame=shot['at']+1)
    strip.select=False
for i,track in enumerate(d['stems'],2):
    p=(folder.parent/track['file']).resolve()
    if folder.parent not in p.parents or p.suffix.lower()!='.wav':
        raise ValueError('Expected a local WAV')
    audio=seq.strips.new_sound(track['label'],str(p),i,1)
    audio.sound.pack()
    audio.sound.filepath='//'+p.name
    audio.show_waveform=True
    audio.select=False
    seq.channels[i].name=track['label']
bpy.data.texts.new('Edit notes').write('Graded picture from master.mp4. Keep both files together.\n'
    'Packed audio is pre-limiter. Recheck peaks before export.\n\n'+json.dumps(d,ensure_ascii=False,indent=2))
if bpy.context.screen:
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.type='SEQUENCE_EDITOR'
            area.spaces.active.view_type='SEQUENCER_PREVIEW'
s.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,relative_remap=False)
bpy.ops.wm.open_mainfile(filepath=str(out))
timeline=bpy.context.scene.sequence_editor.strips
clips=sorted([k for k in timeline if k.type=='MOVIE'],key=lambda k:k.frame_final_start)
if len(clips)!=len(cuts) or not all((c.frame_final_start,c.frame_final_end)==(q['at']+1,q['at']+q['frames']+1)
    and Path(bpy.path.abspath(c.filepath)).resolve()==movie for c,q in zip(clips,cuts)):
    raise ValueError('Reopened cut mismatch')
tracks=sorted([k for k in timeline if k.type=='SOUND'],key=lambda k:k.channel)
if len(tracks)!=len(d['stems']) or not all(k.sound.packed_file and k.frame_duration==n and
    bytes(k.sound.packed_file.data)==(folder.parent/q['file']).read_bytes() for k,q in zip(tracks,d['stems'])):
    raise ValueError('Packed audio mismatch')
print('Verified',len(clips),'cuts and',len(tracks),'packed tracks')
