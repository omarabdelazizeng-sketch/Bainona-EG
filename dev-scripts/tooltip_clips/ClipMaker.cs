// Draws a tooltip clip (640 x 400, no sound) and encodes it to H.264 .mp4 with
// Windows' own Media Foundation, so nothing has to be installed.
// Compiled by make_tooltip_clip.ps1 (C# 5, Windows PowerShell 5.1). Rules: docs/tooltip-clips.md
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Bainona.Clips
{
    public class Item
    {
        public string Id, Type, Text, Fill, Stroke, Font;
        public double X, Y, W, H, X2, Y2, Size = 13, Thickness = 1.5, Radius, Opacity = 1;
        public bool Bold, Visible, Shadow;
        public string Align = "left";
        public BitmapSource Image;
        public double From, To, Start = -10;       // the opacity fade that is running
        public double Alpha(double t)
        {
            double k = Math.Max(0, Math.Min(1, (t - Start) / Clip.Fade));
            return From + (To - From) * k;
        }
        public void Turn(bool on, double t) { From = Alpha(t); To = on ? 1 : 0; Start = t; }
    }

    public class Step
    {
        public string Caption = "", Key = "";
        public bool HasTarget, Click;
        public Point Target;
        public double Move = 0.7, Hold = 0.9;
        public List<string> Show = new List<string>(), Hide = new List<string>();
        public double Length { get { return (HasTarget ? Move : 0) + (Click ? Clip.ClickTime : 0) + Hold; } }
    }

    public class Clip
    {
        public const int Width = 640, Height = 400, Fps = 25;
        public const double Fade = 0.22, ClickTime = 0.35, Strip = 44, Bar = 60;   // Revit shows the clip at half size: keep text large

        public string Label = "";
        public BitmapSource Icon;
        public Dictionary<string, Color> Colors = new Dictionary<string, Color>();
        public Dictionary<string, FontFamily> Fonts = new Dictionary<string, FontFamily>();
        public List<Item> Items = new List<Item>();
        public List<Step> Steps = new List<Step>();
        public Point Cursor = new Point(330, 230);

        public double Seconds { get { double s = 0; foreach (Step x in Steps) s += x.Length; return s; } }

        public Brush B(string name, double opacity = 1)
        {
            Color c;
            if (!Colors.TryGetValue(name, out c)) throw new Exception("No colour called '" + name + "' in OAColors.Light.xaml");
            SolidColorBrush b = new SolidColorBrush(c); b.Opacity = opacity; b.Freeze(); return b;
        }

        FormattedText T(string text, double size, string color, bool bold, string font)
        {
            Typeface face = new Typeface(Fonts[font ?? "body"], FontStyles.Normal,
                bold ? FontWeights.SemiBold : FontWeights.Normal, FontStretches.Normal);
#pragma warning disable 618
            return new FormattedText(text, System.Globalization.CultureInfo.InvariantCulture,
                FlowDirection.LeftToRight, face, size, B(color));
#pragma warning restore 618
        }

        void DrawItem(DrawingContext c, Item i, double a)
        {
            c.PushOpacity(a * i.Opacity);
            Pen pen = i.Stroke == null ? null : new Pen(B(i.Stroke), i.Thickness);
            Brush fill = i.Fill == null ? null : B(i.Fill);
            Rect r = new Rect(i.X, i.Y, Math.Max(0, i.W), Math.Max(0, i.H));
            if (i.Shadow)
                for (int k = 5; k > 0; k--)
                    c.DrawRoundedRectangle(B("TextPrimary", 0.035), null, new Rect(r.X - k, r.Y - k + 2, r.Width + 2 * k, r.Height + 2 * k), 4 + k, 4 + k);
            switch (i.Type)
            {
                case "window": case "image": c.DrawImage(i.Image, r);
                    if (i.Type == "window") c.DrawRectangle(null, new Pen(B("BorderMedium"), 1), r);
                    break;
                case "rect": c.DrawRoundedRectangle(fill, pen, r, i.Radius, i.Radius); break;
                case "line": c.DrawLine(pen, new Point(i.X, i.Y), new Point(i.X2, i.Y2)); break;
                case "ellipse": c.DrawEllipse(fill, pen, new Point(i.X + i.W / 2, i.Y + i.H / 2), i.W / 2, i.H / 2); break;
                case "text":
                    FormattedText t = T(i.Text, i.Size, i.Fill ?? "TextPrimary", i.Bold, i.Font);
                    double x = i.Align == "center" ? i.X - t.Width / 2 : i.Align == "right" ? i.X - t.Width : i.X;
                    c.DrawText(t, new Point(x, i.Y)); break;
                default: throw new Exception("Unknown item type '" + i.Type + "'");
            }
            c.Pop();
        }

        static readonly Geometry Arrow = Geometry.Parse("M0,0 L0,17.5 L4.2,13.6 L7.2,20.4 L10,19.2 L7,12.5 L12.6,12.5 Z");

        // State of the moving parts at time t; steps are applied once, in order.
        int applied = -1; double stepStart; Point from;
        Dictionary<string, Item> byId;

        Item Find(string id)
        {
            Item i;
            if (!byId.TryGetValue(id, out i)) throw new Exception("No item called '" + id + "'");
            return i;
        }

        public void Reset()
        {
            byId = new Dictionary<string, Item>();
            foreach (Item i in Items) { if (byId.ContainsKey(i.Id)) throw new Exception("Two items are called '" + i.Id + "'"); byId[i.Id] = i; i.From = i.To = i.Visible ? 1 : 0; i.Start = -10; }
            foreach (Step s in Steps) { if (s.Length < 1.0 / Fps) throw new Exception("Step '" + s.Caption + "' takes no time: set hold"); foreach (string n in s.Show) Find(n); foreach (string n in s.Hide) Find(n); }
            applied = -1; stepStart = 0; from = Cursor; index = 0;
        }
        int index;

        // Show and hide what the current step asks for, once.
        void ApplyStep(double t)
        {
            if (applied >= index) return;
            foreach (string n in Steps[index].Hide) Find(n).Turn(false, t);
            foreach (string n in Steps[index].Show) Find(n).Turn(true, t);
            applied = index;
        }

        public Visual Frame(double t)
        {
            while (index < Steps.Count - 1 && t >= stepStart + Steps[index].Length - 1e-9)
            {
                ApplyStep(t);      // a step can end between two frames, before its change was drawn
                if (Steps[index].HasTarget) from = Steps[index].Target;
                stepStart += Steps[index].Length; index++;
            }
            Step s = Steps[index];
            double local = t - stepStart;
            double move = s.HasTarget ? s.Move : 0;
            Point at = from;
            if (s.HasTarget)
            {
                double k = move > 0 ? Math.Min(1, local / move) : 1; k = k * k * (3 - 2 * k);
                at = new Point(from.X + (s.Target.X - from.X) * k, from.Y + (s.Target.Y - from.Y) * k);
            }
            double change = move + (s.Click ? 0.12 : 0);
            if (local >= change - 1e-9) ApplyStep(t);

            DrawingVisual v = new DrawingVisual();
            TextOptions.SetTextFormattingMode(v, TextFormattingMode.Ideal);
            RenderOptions.SetBitmapScalingMode(v, BitmapScalingMode.HighQuality);
            using (DrawingContext c = v.RenderOpen())
            {
                c.DrawRectangle(B("BgInput"), null, new Rect(0, 0, Width, Height));
                foreach (Item i in Items) { double a = i.Alpha(t); if (a > 0.004) DrawItem(c, i, a); }

                // the ribbon strip: tab name, icon, button name
                c.DrawRectangle(B("BgPage"), null, new Rect(0, 0, Width, Strip));
                c.DrawRectangle(B("BorderLight"), null, new Rect(0, Strip - 1, Width, 1));
                FormattedText tab = T("Bainona", 21, "BrandNavyLight", true, null);
                c.DrawText(tab, new Point(14, 7));
                c.DrawRectangle(B("BrandNavyLight"), null, new Rect(14, 37, tab.Width, 3));
                if (Icon != null) c.DrawImage(Icon, new Rect(116, 6, 32, 32));
                c.DrawText(T(Label, 21, "TextPrimary", false, null), new Point(156, 7));

                // the caption bar
                c.DrawRectangle(B("CaptionBar"), null, new Rect(0, Height - Bar, Width, Bar));
                c.DrawRectangle(B("BrandNavyLight"), null, new Rect(0, Height - Bar, Width, 2));
                bool same = index > 0 && Steps[index - 1].Caption == s.Caption;
                c.PushOpacity(same ? 1 : Math.Min(1, local / Fade));
                FormattedText cap = T(s.Caption, 27, "TextOnNavy", true, null);
                if (cap.Width > Width - 32) throw new Exception("Caption too wide: " + s.Caption);
                c.DrawText(cap, new Point((Width - cap.Width) / 2, Height - Bar + 12));
                c.Pop();

                double ring = local - move;
                if (s.Click && ring >= 0 && ring < 0.45)
                {
                    double k = ring / 0.45;
                    c.DrawEllipse(null, new Pen(B("BrandNavyLight", 1 - k), 4), at, 8 + 22 * k, 8 + 22 * k);
                }
                c.PushTransform(new TranslateTransform(at.X, at.Y)); c.PushTransform(new ScaleTransform(1.6, 1.6));
                c.DrawGeometry(B("BgInput"), new Pen(B("TextPrimary"), 1.3), Arrow);
                c.Pop(); c.Pop();
                if (s.Key != "")
                {
                    FormattedText key = T(s.Key, 20, "TextOnNavy", true, null);
                    c.DrawRoundedRectangle(B("CaptionBar"), null, new Rect(at.X + 24, at.Y + 22, key.Width + 16, 32), 3, 3);
                    c.DrawText(key, new Point(at.X + 32, at.Y + 24));
                }
            }
            return v;
        }

        BitmapSource Paint(double t)
        {
            RenderTargetBitmap b = new RenderTargetBitmap(Width, Height, 96, 96, PixelFormats.Pbgra32);
            b.Render(Frame(t)); return b;
        }

        static void SavePng(BitmapSource b, string path)
        {
            PngBitmapEncoder e = new PngBitmapEncoder(); e.Frames.Add(BitmapFrame.Create(b));
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (FileStream f = File.Create(path)) e.Save(f);
        }

        // One picture with the end of every step, to look at before encoding.
        public void Sheet(string path)
        {
            Reset();
            int cols = 3, rows = (Steps.Count + cols - 1) / cols;
            DrawingVisual v = new DrawingVisual();
            using (DrawingContext c = v.RenderOpen())
            {
                double end = 0; int n = 0, frame = 0;
                foreach (Step s in Steps)
                {
                    end += s.Length; BitmapSource b = null;
                    for (; frame / (double)Fps < end - 1e-9; frame++) b = Paint(frame / (double)Fps);
                    c.DrawImage(b, new Rect((n % cols) * (Width + 8), (n / cols) * (Height + 8), Width, Height)); n++;
                }
            }
            RenderTargetBitmap o = new RenderTargetBitmap(cols * (Width + 8), rows * (Height + 8), 96, 96, PixelFormats.Pbgra32);
            o.Render(v); SavePng(o, path);
        }

        public void Encode(string path, int quality)
        {
            Reset();
            int frames = (int)Math.Round(Seconds * Fps);
            using (Mp4 mp4 = new Mp4(path, Width, Height, Fps, quality))
            {
                byte[] px = new byte[Width * Height * 4];
                for (int f = 0; f < frames; f++) { Paint(f / (double)Fps).CopyPixels(px, Width * 4, 0); mp4.Add(px); }
                mp4.Finish();
            }
        }
    }

    // ---- Media Foundation: only the calls used here; the other slots keep the COM order -------------
    [ComImport, Guid("2cd2d921-c447-44a7-a13c-4adabfc247e3"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFAttributes
    {
        void _01(); void _02(); void _03(); void _04(); void _05(); void _06(); void _07(); void _08(); void _09(); void _10();
        void _11(); void _12(); void _13(); void _14(); void _15(); void _16(); void _17(); void _18();
        void SetUINT32([MarshalAs(UnmanagedType.LPStruct)] Guid key, uint value);
        void SetUINT64([MarshalAs(UnmanagedType.LPStruct)] Guid key, ulong value);
        void _21();
        void SetGUID([MarshalAs(UnmanagedType.LPStruct)] Guid key, [MarshalAs(UnmanagedType.LPStruct)] Guid value);
    }

    [ComImport, Guid("c40a00f2-b93a-4d80-ae8c-5a1c634f58e4"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFSample
    {
        void _01(); void _02(); void _03(); void _04(); void _05(); void _06(); void _07(); void _08(); void _09(); void _10();
        void _11(); void _12(); void _13(); void _14(); void _15(); void _16(); void _17(); void _18(); void _19(); void _20();
        void _21(); void _22(); void _23(); void _24(); void _25(); void _26(); void _27(); void _28(); void _29(); void _30();
        void _31(); void _32(); void _33();
        void SetSampleTime(long time);
        void _35();
        void SetSampleDuration(long duration);
        void _37(); void _38(); void _39();
        void AddBuffer(IMFMediaBuffer buffer);
    }

    [ComImport, Guid("045FA593-8799-42b8-BC8D-8968C6453507"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFMediaBuffer
    {
        void Lock(out IntPtr data, out int max, out int current);
        void Unlock();
        void _03();
        void SetCurrentLength(int length);
    }

    [ComImport, Guid("3137f1cd-fe5e-4805-a5d8-fb477448cb3d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFSinkWriter
    {
        void AddStream(IMFAttributes type, out int stream);
        void SetInputMediaType(int stream, IMFAttributes type, IMFAttributes encoding);
        void BeginWriting();
        void WriteSample(int stream, IMFSample sample);
        void _05(); void _06(); void _07(); void _08();
        void Finalize_();
    }

    class Mp4 : IDisposable
    {
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFStartup(int version, int flags);
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFShutdown();
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFCreateMediaType(out IMFAttributes type);
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFCreateAttributes(out IMFAttributes attributes, int size);
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFCreateSample(out IMFSample sample);
        [DllImport("mfplat.dll", PreserveSig = false)] static extern void MFCreateMemoryBuffer(int size, out IMFMediaBuffer buffer);
        [DllImport("mfreadwrite.dll", PreserveSig = false)]
        static extern void MFCreateSinkWriterFromURL([MarshalAs(UnmanagedType.LPWStr)] string url, IntPtr stream, IMFAttributes attributes, out IMFSinkWriter writer);

        static readonly Guid Major = new Guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f"), Sub = new Guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5"),
            Rate = new Guid("20332624-fb0d-4d9e-bd0d-cbf6786c102e"), Interlace = new Guid("e2724bb8-e676-4806-b4b2-a8d6efb44ccd"),
            Size = new Guid("1652c33d-d6b2-4012-b834-72030849a37d"), FrameRate = new Guid("c459a2e8-3d2c-4e44-b132-fee5156c7bb0"),
            Aspect = new Guid("c6376a1e-8d0a-4027-be45-6d9a0ad39bb6"), Stride = new Guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6"),
            Profile = new Guid("ad76a80b-2d5c-4e0b-b375-64e520137036"),
            Video = new Guid("73646976-0000-0010-8000-00AA00389B71"), H264 = new Guid("34363248-0000-0010-8000-00AA00389B71"),
            Nv12 = new Guid("3231564E-0000-0010-8000-00AA00389B71"),
            Range = new Guid("c21b8ee5-b956-4071-8daf-325edf5cab11"), Matrix = new Guid("3e23d450-2c75-4d25-a00e-b91670d12327"),
            RateMode = new Guid("1c0608e9-370c-4710-8a58-cb6181c42423"), Quality = new Guid("fcbf57a3-7ea5-4b0c-9644-69b40c39c391"),
            KeyFrames = new Guid("95f31b26-95a4-41aa-9303-246a7fc6eef1");

        IMFSinkWriter writer; int stream; long n; readonly long tick; readonly int w, h; bool open;

        static IMFAttributes Kind(Guid sub, int w, int h, int fps)
        {
            IMFAttributes t; MFCreateMediaType(out t);
            t.SetGUID(Major, Video); t.SetGUID(Sub, sub); t.SetUINT32(Interlace, 2);
            t.SetUINT64(Size, ((ulong)w << 32) | (uint)h);
            t.SetUINT64(FrameRate, ((ulong)fps << 32) | 1);
            t.SetUINT64(Aspect, (1UL << 32) | 1);
            t.SetUINT32(Range, 1); t.SetUINT32(Matrix, 2);       // full range, BT.601; see ToNv12
            return t;
        }

        // Quality, not a bit rate: a fixed low rate blurs small text, and a still picture costs almost nothing.
        public Mp4(string path, int width, int height, int fps, int quality)
        {
            w = width; h = height;
            tick = 10000000L / fps;
            MFStartup(0x20070, 0); open = true;
            MFCreateSinkWriterFromURL(path, IntPtr.Zero, null, out writer);
            IMFAttributes o = Kind(H264, w, h, fps);
            o.SetUINT32(Rate, 400000); o.SetUINT32(Profile, 77);              // Main profile
            writer.AddStream(o, out stream);
            IMFAttributes i = Kind(Nv12, w, h, fps);
            i.SetUINT32(Stride, (uint)w);
            IMFAttributes e; MFCreateAttributes(out e, 3);
            e.SetUINT32(RateMode, 3); e.SetUINT32(Quality, (uint)quality); e.SetUINT32(KeyFrames, (uint)(fps * 20));
            writer.SetInputMediaType(stream, i, e);
            writer.BeginWriting();
        }

        // BGRA to NV12, full range (0-255). With the usual 16-235, WPF's player shows white as grey.
        byte[] ToNv12(byte[] p)
        {
            byte[] o = new byte[w * h * 3 / 2];
            for (int k = 0; k < w * h; k++)
                o[k] = (byte)(0.5 + 0.299 * p[4 * k + 2] + 0.587 * p[4 * k + 1] + 0.114 * p[4 * k]);
            for (int y = 0; y < h; y += 2)
                for (int x = 0; x < w; x += 2)
                {
                    int a = 4 * (y * w + x), b = a + 4 * w;
                    double blue = (p[a] + p[a + 4] + p[b] + p[b + 4]) / 4.0, green = (p[a + 1] + p[a + 5] + p[b + 1] + p[b + 5]) / 4.0,
                        red = (p[a + 2] + p[a + 6] + p[b + 2] + p[b + 6]) / 4.0;
                    int c = w * h + (y / 2) * w + x;
                    o[c] = (byte)Math.Min(255, 128.5 - 0.168736 * red - 0.331264 * green + 0.5 * blue);
                    o[c + 1] = (byte)Math.Min(255, 128.5 + 0.5 * red - 0.418688 * green - 0.081312 * blue);
                }
            return o;
        }

        public void Add(byte[] bgra)
        {
            byte[] pixels = ToNv12(bgra);
            IMFMediaBuffer b; MFCreateMemoryBuffer(pixels.Length, out b);
            IntPtr p; int max, cur; b.Lock(out p, out max, out cur);
            Marshal.Copy(pixels, 0, p, pixels.Length); b.Unlock(); b.SetCurrentLength(pixels.Length);
            IMFSample s; MFCreateSample(out s);
            s.AddBuffer(b); s.SetSampleTime(n * tick); s.SetSampleDuration(tick); n++;
            writer.WriteSample(stream, s);
            Marshal.ReleaseComObject(s); Marshal.ReleaseComObject(b);
        }

        public void Finish() { writer.Finalize_(); }

        public void Dispose()
        {
            if (writer != null) { Marshal.ReleaseComObject(writer); writer = null; }
            if (open) { MFShutdown(); open = false; }
        }
    }
}
