// CDR -> DXF pelo próprio CorelDRAW (automação COM): o formato .cdr é fechado e só o Corel o lê
// com fidelidade em todas as versões. Lê a geometria exibida de cada forma, em milímetros, e grava
// trechos retos como LWPOLYLINE e trechos Bézier como SPLINE cúbica (o leitor DXF do programa junta
// as pontas). Texto vira TEXT (o importador o ignora e avisa), bitmap é descartado.
using System.Diagnostics;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.IO;
using ACadSharp.Tables;
using CSMath;

static class Cdr
{
    const int Millimeter = 3;                  // cdrMillimeter
    const int BitmapShape = 5, TextShape = 6, GuidelineShape = 9;
    const int CurveSegment = 1;                // cdrCurveSegment (o resto é reta)

    public static void ToDxf(string src, string dst)
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("CDR só é lido no Windows");
        var type = Type.GetTypeFromProgID("CorelDRAW.Application")
            ?? throw new InvalidOperationException("CorelDRAW não está instalado neste computador");
        // aberto pelo usuário: usa a mesma instância, sem escondê-la nem fechá-la
        var before = Process.GetProcessesByName("CorelDRW").Select(p => p.Id).ToHashSet();
        dynamic app = Activator.CreateInstance(type)!;
        dynamic? doc = null;
        try
        {
            doc = app.OpenDocument(Path.GetFullPath(src));
            doc.Unit = Millimeter;
            var cad = new CadDocument();
            cad.Header.InsUnits = ACadSharp.Types.Units.UnitsType.Millimeters;
            foreach (dynamic page in doc.Pages)
                foreach (dynamic layer in page.Layers)
                {
                    if (layer.IsSpecialLayer || !layer.Visible) continue;
                    string name = layer.Name;
                    if (!cad.Layers.TryGetValue(name, out var lay))
                    {
                        lay = new Layer(name);
                        cad.Layers.Add(lay);
                    }
                    foreach (dynamic shape in layer.Shapes) Add(cad, lay, shape);
                }
            DxfWriter.Write(dst, cad, false, null, (s, e) => { });
        }
        finally
        {
            if (doc != null)
            {
                doc.Dirty = false;
                doc.Close();
                doc = null;
            }
            if (before.Count == 0) Quit(app);
        }
    }

    // O Corel só sai quando não restam referências COM; as das formas lidas ficam nos objetos
    // dinâmicos até o coletor passar. Se mesmo assim não sair, encerra o processo que este comando abriu.
    static void Quit(dynamic app)
    {
        GC.Collect();
        GC.WaitForPendingFinalizers();
        try { app.Quit(); } catch { }
        System.Runtime.InteropServices.Marshal.FinalReleaseComObject(app);
        GC.Collect();
        GC.WaitForPendingFinalizers();
        foreach (var p in Process.GetProcessesByName("CorelDRW"))
            if (!p.WaitForExit(15000)) p.Kill();
    }

    static void Add(CadDocument cad, Layer lay, dynamic shape)
    {
        int t = shape.Type;
        if (t == BitmapShape || t == GuidelineShape) return;
        if (t == TextShape)
        {
            // o texto de verdade orienta a separação por material na importação ("MDF 18MM" acima da coluna)
            string valor;
            try { valor = string.Join(" ", ((string)shape.Text.Story.Text).Split(new[] { '\r', '\n', '\v' }, StringSplitOptions.RemoveEmptyEntries)).Trim(); }
            catch { valor = ""; }
            cad.Entities.Add(new TextEntity
            {
                Layer = lay, Value = valor.Length > 0 ? valor : "texto", Height = Math.Max(0.1, (double)shape.SizeHeight),
                InsertPoint = new XYZ(shape.LeftX, shape.BottomY, 0)
            });
            return;
        }
        dynamic? clip = shape.PowerClip;
        if (clip != null)
            foreach (dynamic s in clip.Shapes) Add(cad, lay, s);
        if (shape.Shapes.Count > 0)            // grupo e grupos de efeito: os filhos
        {
            foreach (dynamic s in shape.Shapes) Add(cad, lay, s);
            return;
        }
        dynamic? curve;
        try { curve = shape.DisplayCurve; } catch { return; }   // forma sem contorno
        if (curve == null) return;
        foreach (dynamic sub in curve.SubPaths) AddPath(cad, lay, sub);
    }

    static void AddPath(CadDocument cad, Layer lay, dynamic sub)
    {
        bool closed = sub.Closed, curved = false;
        var run = new List<XY>();
        void Flush()
        {
            if (run.Count > 1)
                cad.Entities.Add(new LwPolyline(run.Select(p => new LwPolyline.Vertex(p))) { Layer = lay });
            run.Clear();
        }
        foreach (dynamic seg in sub.Segments)
        {
            var a = new XY(seg.StartNode.PositionX, seg.StartNode.PositionY);
            var b = new XY(seg.EndNode.PositionX, seg.EndNode.PositionY);
            if ((int)seg.Type == CurveSegment)
            {
                curved = true;
                Flush();
                var sp = new Spline { Layer = lay, Degree = 3 };
                sp.ControlPoints.Add(new XYZ(a.X, a.Y, 0));
                sp.ControlPoints.Add(new XYZ(seg.StartingControlPointX, seg.StartingControlPointY, 0));
                sp.ControlPoints.Add(new XYZ(seg.EndingControlPointX, seg.EndingControlPointY, 0));
                sp.ControlPoints.Add(new XYZ(b.X, b.Y, 0));
                sp.Knots.AddRange(new double[] { 0, 0, 0, 0, 1, 1, 1, 1 });
                cad.Entities.Add(sp);
                continue;
            }
            if (run.Count == 0) run.Add(a);
            run.Add(b);
        }
        // contorno só de retas: uma polilinha fechada, sem depender da junção de pontas
        if (closed && !curved && run.Count > 2)
        {
            if (run[0].Equals(run[^1])) run.RemoveAt(run.Count - 1);
            cad.Entities.Add(new LwPolyline(run.Select(p => new LwPolyline.Vertex(p))) { Layer = lay, IsClosed = true });
            return;
        }
        Flush();
    }
}
