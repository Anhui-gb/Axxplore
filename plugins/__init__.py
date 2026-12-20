"""Axxplore 插件目录。

每个插件占一个子目录，目录内必须包含 ``__init__.py`` 与 ``plugin.py``，
``plugin.py`` 中至少定义一个继承 :class:`core.plugin_base.AxxPlugin` 的类::

    plugins/my_plugin/
        __init__.py
        plugin.py          # class MyPlugin(AxxPlugin): ...
        assets/            # 可选：插件自己的图标
        ui.py              # 可选：插件自己的界面

把第三方插件文件夹整个复制到这里，重启 Axxplore（或在“插件管理”里点“重新扫描”）
即可加载，无需修改主程序源码。
"""
