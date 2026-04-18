import os

REPLACEMENTS = {
    'CornerRadius="8"': 'CornerRadius="0"',
    'Background="#1C1C1C"': 'Background="{DynamicResource CyberBlack}"',
    'Background="#252525"': 'Background="{DynamicResource DeepSlate}"',
    'Background="#2A2A2A"': 'Background="{DynamicResource DeepSlate}"',
    'RowBackground="#252525"': 'RowBackground="{DynamicResource DeepSlate}"',
    'AlternatingRowBackground="#2A2A2A"': 'AlternatingRowBackground="{DynamicResource DeepSlate}"',
    'Foreground="#FF9A2E"': 'Foreground="{DynamicResource BrandEmerald}"',
    'BorderBrush="#FF9A2E"': 'BorderBrush="{DynamicResource BrandEmerald}"',
    'Foreground="#E0E0E0"': 'Foreground="{DynamicResource TextLight}"',
    'Foreground="#A0A0A0"': 'Foreground="{DynamicResource TextMuted}"',
    'Background="#404040"': 'Background="{DynamicResource DeepSlate}"',
    'BorderBrush="#404040"': 'BorderBrush="Transparent"',
}

base = r"C:\Users\Nagy\AppData\Roaming\myRevitExtension\Bainona-EG.extension"
for root, dirs, files in os.walk(base):
    for f in files:
        if f.endswith('.xaml') and f != "OAStyles.xaml":
            filepath = os.path.join(root, f)
            try:
                with open(filepath, 'r', encoding='utf-8') as file:
                    content = file.read()
            except Exception as e:
                continue
                
            new_content = content
            for k, v in REPLACEMENTS.items():
                new_content = new_content.replace(k, v)
                
            if new_content != content:
                print(f"Updated {f}")
                with open(filepath, 'w', encoding='utf-8') as file:
                    file.write(new_content)
