"""(مراجعة 2026-12-08) ويندوز: إذا مِرصاد انسدّ فجأة (End task، تعطّل، انطفاء الشاشة السودة بالقوة) البرامج اللي شغّلها
(ffmpeg اللي يسجّل للعدّاد مثلاً) تبقى شغّالة لحالها وتمسك اتصال جهاز التسجيل، والتشغيلة الجاية تشغّل نسخة ثانية فوگها.
هنا نربطها بـ «Job» ويندوز: أول ما تنسد عملية مِرصاد بأي طريقة، ويندوز نفسه يسدّ كل اللي وراها."""
import os

_JOB = {}


def _job():
    if 'h' in _JOB: return _JOB['h']
    _JOB['h'] = None
    import ctypes
    from ctypes import wintypes as W
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype = W.HANDLE; k.CreateJobObjectW.argtypes = (ctypes.c_void_p, W.LPCWSTR)
    k.SetInformationJobObject.argtypes = (W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD)
    k.AssignProcessToJobObject.argtypes = (W.HANDLE, W.HANDLE)

    class Basic(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64), ('LimitFlags', W.DWORD),
                    ('MinimumWorkingSetSize', ctypes.c_size_t), ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', W.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', W.DWORD), ('SchedulingClass', W.DWORD)]

    class Ext(ctypes.Structure):
        _fields_ = [('Basic', Basic), ('Io', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
    h = k.CreateJobObjectW(None, None)
    if not h: return None
    info = Ext(); info.Basic.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)): return None   # JobObjectExtendedLimitInformation
    _JOB.update(h=h, k=k)   # المقبض يبقى مفتوح لحد ما تموت العملية، وويندوز يسدّه ويّا كل اللي بيه
    return h


def own(p):
    """اربط عملية بنت بمِرصاد: تنسد وياه. على غير ويندوز ما يسوي شي."""
    if os.name != 'nt' or p is None: return p
    try:
        h = _job()
        if h: _JOB['k'].AssignProcessToJobObject(h, int(p._handle))
    except Exception: pass
    return p
