import os

import bpy
from bpy.app.translations import pgettext_iface as _

from . import bridge, scene_jobs

DETAIL_GROUP = "SK_detail"  # the same name as in core.remesh, which needs Blender's mesh tools to import

PRESETS = {"MOBILE": (5_000, 1024), "GAME": (20_000, 2048), "CHARACTER": (40_000, 2048), "RENDER": (80_000, 4096)}


def _per_face(settings):
    """Triangles in one face of the result: a quad is two."""
    return 2 if settings.mode == "QUADS" else 1


def _custom(settings):
    """Any number typed by hand turns the preset into Custom, so the panel never shows a preset that is not used."""
    if settings.preset != "CUSTOM" and PRESETS[settings.preset] != (settings.target_tris, int(settings.texture_size)):
        settings.preset = "CUSTOM"


def _use_preset(settings, _context):
    if settings.preset in PRESETS:
        settings.target_tris, texture = PRESETS[settings.preset]
        settings.texture_size = str(texture)


def _faces(name):
    """A count shown in faces of the result (quads in Quads mode) and stored in triangles."""
    def get(settings):
        return max(1, getattr(settings, name) // _per_face(settings))

    def set(settings, value):
        setattr(settings, name, int(value) * _per_face(settings))
        _custom(settings)
    return get, set


class ShapeKeepSettings(bpy.types.PropertyGroup):
    preset: bpy.props.EnumProperty(name="Preset", default="GAME", update=_use_preset, items=[
        ("MOBILE", "Mobile game", "5,000 triangles, 1K textures"),
        ("GAME", "PC game", "20,000 triangles, 2K textures"),
        ("CHARACTER", "Character", "40,000 triangles, 2K textures. Keeps hair and fingers"),
        ("RENDER", "Render", "80,000 triangles, 4K textures"),
        ("CUSTOM", "Custom", "Your own numbers")])
    mode: bpy.props.EnumProperty(name="Mesh", default="QUADS", items=[
        ("QUADS", "Quads", "For characters, animation and further editing"),
        ("TRIS", "Triangles", "Most accurate. Best for props that do not bend")])
    target_tris: bpy.props.IntProperty(name="Triangles", default=20_000, min=200, max=1_000_000)
    count: bpy.props.IntProperty(name="Polygons", min=100, max=1_000_000, soft_max=200_000, step=100,
                                 description="Faces in the result: quads in Quads mode, triangles in Triangles mode",
                                 get=_faces("target_tris")[0], set=_faces("target_tris")[1])
    lod_custom: bpy.props.BoolProperty(name="Own LOD sizes", description="Set the polygons of each LOD yourself")
    lod_step: bpy.props.IntProperty(name="Each LOD keeps", default=50, min=10, max=90, subtype="PERCENTAGE",
                                    description="Share of the polygons of the level before")
    # LODs are always triangles: they are reduced from the result, which keeps its UVs but not its quads.
    lod1_tris: bpy.props.IntProperty(name="LOD1", default=10_000, min=200, max=1_000_000, step=100)
    lod2_tris: bpy.props.IntProperty(name="LOD2", default=5_000, min=200, max=1_000_000, step=100)
    lod3_tris: bpy.props.IntProperty(name="LOD3", default=2_500, min=200, max=1_000_000, step=100)
    symmetry: bpy.props.EnumProperty(name="Symmetry", default="OFF", items=[
        ("OFF", "No", "Each side is meshed on its own"),
        ("AUTO", "Auto", "Use the axis the model is most symmetric across, if there is one"),
        ("X", "X", "Left and right"),
        ("Y", "Y", "Front and back"),
        ("Z", "Z", "Top and bottom")])
    detail_density: bpy.props.FloatProperty(name="Detail strength", default=4.0, min=1.0, max=10.0, step=50, precision=1,
                                            description="How many times denser the painted areas are than the rest")
    engine: bpy.props.EnumProperty(name="Engine", default="GLTF", items=[
        ("GLTF", "Blender / Godot / glTF", "OpenGL normal map; roughness, metallic and AO packed in one ORM texture"),
        ("UNREAL", "Unreal Engine", "DirectX normal map and an ORM texture; PNG files next to the model"),
        ("UNITY", "Unity", "Metallic with smoothness in alpha, and a separate occlusion map; PNG files next to the model")])
    lods: bpy.props.IntProperty(name="LODs", default=0, min=0, max=3,
                                description="Extra lighter copies for distant views: half, a quarter and an eighth of the triangles")
    folder: bpy.props.StringProperty(name="Models", subtype="DIR_PATH", description="Folder with the models to process")
    output_folder: bpy.props.StringProperty(name="Results", subtype="DIR_PATH", description="Another folder for the results")
    output_format: bpy.props.EnumProperty(name="Format", default=".glb", items=[
        (".glb", "GLB", ""), (".fbx", "FBX", "With PNG textures next to each model"), (".blend", "BLEND", "")])
    texture_size: bpy.props.EnumProperty(name="Textures", default="2048", items=[
        ("0", "None", "Shape only"), ("1024", "1K", ""), ("2048", "2K", ""), ("4096", "4K", "")],
        update=lambda settings, _context: _custom(settings))

    def lod_sizes(self):
        """Triangles of each LOD that will be made."""
        if self.lod_custom:
            return [getattr(self, f"lod{level}_tris") for level in range(1, self.lods + 1)]
        return [max(200, int(self.target_tris * (self.lod_step / 100) ** level)) for level in range(1, self.lods + 1)]

    def resolved(self):
        return {"target_tris": self.target_tris, "mode": self.mode, "texture_size": int(self.texture_size), "engine": self.engine,
                "lods": self.lods, "lod_tris": self.lod_sizes() or None, "detail_density": self.detail_density,
                "symmetry": self.symmetry}


class SHAPEKEEP_OT_run(bpy.types.Operator):
    """Make a light copy of the active object. The original is hidden, never changed"""
    bl_idname = "shapekeep.run"
    bl_label = "Make it light"

    @classmethod
    def poll(cls, context):
        busy = scene_jobs.current and scene_jobs.current.state == "running"
        return not busy and context.object is not None and context.object.type == "MESH"

    def execute(self, context):
        settings = context.scene.shapekeep
        try:
            scene_jobs.start(context.object, **settings.resolved())
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class SHAPEKEEP_OT_paint_detail(bpy.types.Operator):
    """Paint where the result needs more detail (face, hands): those areas get about four times more triangles"""
    bl_idname = "shapekeep.paint_detail"
    bl_label = "Paint detail"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == "MESH"

    def execute(self, context):
        obj = context.object
        group = obj.vertex_groups.get(DETAIL_GROUP) or obj.vertex_groups.new(name=DETAIL_GROUP)
        obj.vertex_groups.active_index = group.index
        if obj.mode != "WEIGHT_PAINT":
            bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
        paint = getattr(context.scene.tool_settings.weight_paint, "unified_paint_settings", None)
        if paint is not None:
            paint.weight = 1.0
        return {"FINISHED"}


class SHAPEKEEP_OT_clear_detail(bpy.types.Operator):
    """Forget the painted detail areas"""
    bl_idname = "shapekeep.clear_detail"
    bl_label = "Clear"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.vertex_groups.get(DETAIL_GROUP) is not None

    def execute(self, context):
        context.object.vertex_groups.remove(context.object.vertex_groups[DETAIL_GROUP])
        return {"FINISHED"}


class SHAPEKEEP_OT_run_folder(bpy.types.Operator):
    """Make a light copy of every model in the folder, one after another, with the settings above"""
    bl_idname = "shapekeep.run_folder"
    bl_label = "Process folder"

    def execute(self, context):
        settings = context.scene.shapekeep
        try:
            count = scene_jobs.start_batch(bpy.path.abspath(settings.folder), bpy.path.abspath(settings.output_folder),
                                           settings.output_format, **settings.resolved())
        except (RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, _("Models in the queue: {}").format(count))
        return {"FINISHED"}


class SHAPEKEEP_OT_cancel_folder(bpy.types.Operator):
    """Stop processing the folder; finished files stay"""
    bl_idname = "shapekeep.cancel_folder"
    bl_label = "Stop"

    def execute(self, context):
        scene_jobs.discard_batch()
        return {"FINISHED"}


class SHAPEKEEP_OT_cancel(bpy.types.Operator):
    """Stop the current job"""
    bl_idname = "shapekeep.cancel"
    bl_label = "Cancel"

    def execute(self, context):
        scene_jobs.discard()
        return {"FINISHED"}


class SHAPEKEEP_OT_compare(bpy.types.Operator):
    """Switch between the original and the result"""
    bl_idname = "shapekeep.compare"
    bl_label = "Before / After"

    def execute(self, context):
        job = scene_jobs.current
        original = bpy.data.objects.get(job.source_name) if job else None
        result = bpy.data.objects.get(job.result_name) if job else None
        if not original or not result:
            self.report({"ERROR"}, "The original or the result is gone")
            return {"CANCELLED"}
        show_original = original.hide_get()
        original.hide_set(not show_original)
        result.hide_set(show_original)
        return {"FINISHED"}


class SHAPEKEEP_OT_bridge(bpy.types.Operator):
    """Let an AI assistant on this computer list objects and start jobs through MCP"""
    bl_idname = "shapekeep.bridge"
    bl_label = "AI control"

    def execute(self, context):
        bridge.stop() if bridge.running() else bridge.start()
        return {"FINISHED"}


class SHAPEKEEP_PT_panel(bpy.types.Panel):
    bl_label = "ShapeKeep"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ShapeKeep"

    def draw(self, context):
        layout, settings = self.layout, context.scene.shapekeep
        layout.prop(settings, "preset")
        layout.row().prop(settings, "mode", expand=True)
        column = layout.column(align=True)
        column.prop(settings, "count", text="Quad count" if settings.mode == "QUADS" else "Triangle count")
        column.prop(settings, "texture_size")
        split = layout.split(factor=0.34, align=True)
        split.label(text="Symmetry:")
        split.row(align=True).prop(settings, "symmetry", expand=True)
        layout.prop(settings, "engine")
        layout.prop(settings, "lods")
        if settings.lods:
            self._lods(layout.box(), settings)
        row = layout.row(align=True)
        row.operator("shapekeep.paint_detail", icon="BRUSH_DATA")
        row.operator("shapekeep.clear_detail", text="", icon="X")
        if context.object and context.object.type == "MESH" and DETAIL_GROUP in context.object.vertex_groups:
            layout.prop(settings, "detail_density", slider=True)
        row = layout.row()
        row.scale_y = 1.8
        row.operator("shapekeep.run", icon="MOD_REMESH")
        if scene_jobs.current:
            self._job(layout.box(), scene_jobs.current)
        header, body = layout.panel("shapekeep_folder", default_closed=True)
        header.label(text="Whole folder")
        if body:
            body.prop(settings, "folder")
            body.prop(settings, "output_folder")
            body.prop(settings, "output_format")
            batch = scene_jobs.batch
            if batch and not batch.finished:
                status = batch.status()
                body.label(text=_("Done {} of {}, {} s").format(status["done"], status["total"], status["seconds"]), icon="SORTTIME", translate=False)
                body.operator("shapekeep.cancel_folder", icon="X")
            else:
                body.operator("shapekeep.run_folder", icon="FILE_FOLDER")
                if batch:
                    status = batch.status()
                    failed = status["total"] - status["passed"]
                    body.label(text=_("Shape kept: {} of {}").format(status["passed"], status["total"]), translate=False,
                               icon="ERROR" if failed else "CHECKMARK")
                    for entry in [r for r in status["results"] if not r.get("passed")][:5]:
                        body.label(text=os.path.basename(entry["input"]), icon="ERROR", translate=False)
        layout.separator()
        layout.operator("shapekeep.bridge", icon="LINKED" if bridge.running() else "UNLINKED", depress=bridge.running())

    def _lods(self, box, settings):
        box.prop(settings, "lod_custom")
        column = box.column(align=True)
        if settings.lod_custom:
            column.label(text="Triangles in each LOD:")
            for level in range(1, settings.lods + 1):
                column.prop(settings, f"lod{level}_tris")
            sizes = settings.lod_sizes()
            if any(a >= b for a, b in zip(sizes, [settings.target_tris] + sizes)):
                box.label(text="Each LOD must be smaller than the one before", icon="ERROR")
        else:
            column.prop(settings, "lod_step", slider=True)
            for level, tris in enumerate(settings.lod_sizes(), 1):
                column.label(text=_("LOD{}: {:,} triangles").format(level, tris), translate=False)

    def _job(self, box, job):
        if job.state == "running":
            box.label(text=_("Working: {} s").format(int(job.job.elapsed)), icon="SORTTIME")
            box.operator("shapekeep.cancel", icon="X")
            return
        if job.state == "error":
            box.alert = True
            box.label(text="Failed", icon="ERROR")
            for i in range(0, min(len(job.error), 200), 40):
                box.label(text=job.error[i:i + 40], translate=False)
            return
        report, shape = job.report, job.report["shape"]
        column = box.column(align=True)
        column.alert = not report["passed"]
        column.label(text="Shape kept" if report["passed"] else "Shape changed too much, check it",
                     icon="CHECKMARK" if report["passed"] else "ERROR")
        column = box.column(align=True)
        column.label(text=_("Polygons: {:,} > {:,}").format(report["input"]["faces"], shape["topology"]["faces"]), translate=False)
        column.label(text=_("Triangles: {:,} > {:,}").format(report["input"]["tris"], shape["topology"]["tris"]), translate=False)
        column.label(text=_("Quads: {:.0f}%").format(shape["topology"]["quad_pct"]), translate=False)
        column.label(text=_("Deviation: {:.2f}% of size").format(shape["worst_p95"] * 100), translate=False)
        if report["strategy"] == "quad_dominant":
            column.label(text="Pure quads lost details,", icon="INFO")
            column.label(text="so a mixed mesh was used")
            column.label(text="More triangles may give quads" if report.get("hint") == "MORE_TRIS" else "Try the Triangles mode instead")
        mirror = report.get("symmetry")
        if mirror:
            if mirror.get("applied"):
                column.label(text=_("Mirrored across {}").format(mirror["axis"]), icon="MOD_MIRROR", translate=False)
            elif not mirror.get("used"):
                column.label(text="Not symmetric enough, made without the mirror", icon="INFO")
            else:
                column.label(text="The mirror spoiled the shape, made without it", icon="INFO")
        if report.get("coarse_thin_parts"):
            column.label(text="Thin parts came out rough:", icon="INFO")
            column.label(text="take more triangles")
        specks = report["cleaning"]["specks_removed"]
        if specks:
            column.label(text=_("Floating bits removed: {}").format(specks), translate=False)
        box.operator("shapekeep.compare", icon="ARROW_LEFTRIGHT")


CLASSES = (ShapeKeepSettings, SHAPEKEEP_OT_run, SHAPEKEEP_OT_paint_detail, SHAPEKEEP_OT_clear_detail, SHAPEKEEP_OT_run_folder, SHAPEKEEP_OT_cancel_folder, SHAPEKEEP_OT_cancel, SHAPEKEEP_OT_compare, SHAPEKEEP_OT_bridge, SHAPEKEEP_PT_panel)

_RU = {
    "Preset": "Пресет", "Mobile game": "Мобильная игра", "PC game": "Игра на ПК", "Render": "Рендер", "Character": "Персонаж",
    "More triangles may give quads": "Больше треугольников может дать квады", "Try the Triangles mode instead": "Здесь лучше режим «Треугольники»", "Custom": "Свои настройки", "Engine": "Движок", "Symmetry": "Симметрия", "Symmetry:": "Симметрия:", "Auto": "Авто", "No": "Нет",
    "Each side is meshed on its own": "Каждая сторона строится сама по себе",
    "Use the axis the model is most symmetric across, if there is one": "Взять ось, по которой модель симметричнее всего, если такая есть",
    "Left and right": "Лево и право", "Front and back": "Перед и зад", "Top and bottom": "Верх и низ",
    "Mirrored across {}": "Зеркально по оси {}", "Not symmetric enough, made without the mirror": "Модель недостаточно симметрична, сделано без зеркала",
    "The mirror spoiled the shape, made without it": "Зеркало портило форму, сделано без него", "Polygons": "Полигоны", "Polygons: {:,} > {:,}": "Полигонов: {:,} > {:,}", "Triangles: {:,} > {:,}": "Треугольников: {:,} > {:,}", "Quad count": "Квадов", "Triangle count": "Треугольников", "Own LOD sizes": "Свои размеры LOD", "Each LOD keeps": "Каждый LOD оставляет", "Triangles in each LOD:": "Треугольников в каждом LOD:",
    "LOD{}: {:,} triangles": "LOD{}: {:,} треугольников",
    "Each LOD must be smaller than the one before": "Каждый LOD должен быть меньше предыдущего", "Detail strength": "Сила детализации",
    "Your own numbers": "Свои числа", "Set the polygons of each LOD yourself": "Задать полигоны каждого LOD самому",
    "Share of the polygons of the level before": "Доля полигонов от предыдущего уровня",
    "How many times denser the painted areas are than the rest": "Во сколько раз закрашенные места плотнее остальной модели",
    "Faces in the result: quads in Quads mode, triangles in Triangles mode": "Граней в результате: квадов в режиме «Квады», треугольников в режиме «Треугольники»", "Whole folder": "Целая папка", "Models": "Модели", "Results": "Результаты", "Format": "Формат",
    "Process folder": "Обработать папку", "Stop": "Остановить", "Models in the queue: {}": "Моделей в очереди: {}",
    "Done {} of {}, {} s": "Готово {} из {}, {} с", "Shape kept: {} of {}": "Форма сохранена: {} из {}", "Paint detail": "Рисовать детализацию", "Clear": "Очистить", "LODs": "Уровни LOD",
    "Thin parts came out rough:": "Тонкие детали вышли грубыми:", "take more triangles": "возьми больше треугольников",
    "Quads": "Квады", "Triangles": "Треугольники", "Textures": "Текстуры", "None": "Нет",
    "Make it light": "Облегчить модель", "Cancel": "Отмена", "Before / After": "До / После", "AI control": "Управление через ИИ",
    "Working: {} s": "Считаю: {} с", "Failed": "Не получилось",
    "Pure quads lost details,": "Чистые квады теряли детали,", "so a mixed mesh was used": "поэтому сетка смешанная", "Shape kept": "Форма сохранена",
    "Shape changed too much, check it": "Форма заметно изменилась, проверь", "Quads: {:.0f}%": "Квады: {:.0f}%",
    "Deviation: {:.2f}% of size": "Отклонение: {:.2f}% размера", "Floating bits removed: {}": "Убрано мусора: {}",
}
TRANSLATIONS = {"ru_RU": {(context, en): ru for en, ru in _RU.items() for context in ("*", "Operator")}}
