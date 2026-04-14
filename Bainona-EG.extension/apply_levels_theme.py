import os

filepath = r"C:\Users\Nagy\AppData\Roaming\myRevitExtension\Bainona-EG.extension\Bainona.tab\Views.panel\Column2.stack\Views From Levels.pushbutton\ViewsFromLevelsUI.xaml"

with open(filepath, 'r', encoding='utf-8') as file:
    content = file.read()

# 1. Strip local Resources
res_block_start = content.find("<SolidColorBrush x:Key=\"accent\"")
res_block_end = content.find("<Style x:Key=\"ToolBtn\"")
if res_block_start != -1 and res_block_end != -1:
    content = content[:res_block_start] + content[res_block_end:]

# 2. Swap keys
replacements = {
    'StaticResource bg1': 'DynamicResource CyberBlack',
    'StaticResource bg2': 'DynamicResource DeepSlate',
    'StaticResource bg3': 'DynamicResource DeepSlate',
    'StaticResource accent': 'DynamicResource BrandEmerald',
    'StaticResource white': 'DynamicResource TextLight',
    'StaticResource gray': 'DynamicResource TextMuted',
    'StaticResource ToolBtn': 'DynamicResource BrandSecondaryButton',
    'FontFamily="Poppins"': 'FontFamily="{DynamicResource FontBody}"',
    'CornerRadius="16"': 'CornerRadius="0"',
    'CornerRadius="16,16,0,0"': 'CornerRadius="0"',
    'CornerRadius="0,0,16,16"': 'CornerRadius="0"',
    
    # Checkbox update
    'Style="{StaticResource DarkCheck}"': '', # We'll just let forms inherit basic checkbox
    
    # Hardcoded background colors inside styles
    'Background="#2B2B2B"': 'Background="{DynamicResource DeepSlate}"',
    'Foreground="#999999"': 'Foreground="{DynamicResource TextMuted}"',
    'Background="#1C1C1C"': 'Background="{DynamicResource CyberBlack}"',
    'Foreground="#F2F2F2"': 'Foreground="{DynamicResource TextLight}"',
    'Background="#222222"': 'Background="{DynamicResource DeepSlate}"',
    'Background="#3A3A3A"': 'Background="{DynamicResource DeepSlate}"',
    'Background="#FF9A2E"': 'Background="{DynamicResource BrandEmerald}"',
    'Foreground="#1C1C1C"': 'Foreground="{DynamicResource CyberBlack}"',
    'Background="#4A4A4A"': 'Background="{DynamicResource DeepSlate}"',
    'BorderBrush="#3A3A3A"': 'BorderBrush="Transparent"',
}

for k, v in replacements.items():
    content = content.replace(k, v)

with open(filepath, 'w', encoding='utf-8') as file:
    file.write(content)
print("Updated ViewsFromLevelsUI.xaml")
