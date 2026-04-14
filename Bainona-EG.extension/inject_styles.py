import os

files_to_fix = [
    r"C:\Users\Nagy\AppData\Roaming\myRevitExtension\Bainona-EG.extension\Bainona.tab\Views.panel\Column2.stack\Views From Levels.pushbutton\vfl_window.py",
    r"C:\Users\Nagy\AppData\Roaming\myRevitExtension\Bainona-EG.extension\Bainona.tab\Views.panel\Column2.stack\View Manager.pushbutton\vm_window.py",
    r"C:\Users\Nagy\AppData\Roaming\myRevitExtension\Bainona-EG.extension\Bainona.tab\Views.panel\Column2.stack\View Manager.pushbutton\rename_window.py"
]

injection_code = """
        from System import Uri, UriKind
        from System.Windows import ResourceDictionary
        style_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)
"""

for path in files_to_fix:
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if "res_dict.Source = Uri(" not in content:
        # Find wpf.LoadComponent(self, PATH_XAML)
        load_comp = "wpf.LoadComponent(self, PATH_XAML)"
        idx = content.find(load_comp)
        if idx != -1:
            idx += len(load_comp)
            new_content = content[:idx] + "\n" + injection_code + content[idx:]
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            print(f"Injected into {os.path.basename(path)}")
