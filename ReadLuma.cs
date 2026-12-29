using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Reflection;
[assembly: AssemblyTitle("ReadLuma")]
[assembly: AssemblyDescription("Live narration for your books")]
[assembly: AssemblyProduct("ReadLuma")]
[assembly: AssemblyVersion("1.0.1.0")]

internal static class ReadLuma {
    [STAThread]
    static void Main(string[] args) {
        string dir=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"app");
        string py=Path.Combine(dir,@"runtime\pythonw.exe");
        try {
            if(!File.Exists(py)||!File.Exists(Path.Combine(dir,"reader.py")))
                throw new FileNotFoundException("ReadLuma is missing files. Run Setup again, or extract the entire portable ZIP.");
            string input = args.Length==0 ? "" : Path.GetFullPath(args[0]);
            if(input!="" && !File.Exists(input)) throw new FileNotFoundException("This book could not be found.");
            var start=new ProcessStartInfo(py, "-B reader.py" + (input=="" ? "" : " \""+input+"\""));
            start.WorkingDirectory=dir;
            start.UseShellExecute=false;
            start.CreateNoWindow=true;
            string data=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Data");
            string temp=Path.Combine(data,"Temp");
            Directory.CreateDirectory(temp);
            start.EnvironmentVariables["READLUMA_DATA"]=data;
            foreach(string key in new[]{"TEMP","TMP","TMPDIR"})
                start.EnvironmentVariables[key]=temp;
            start.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
            start.EnvironmentVariables["HF_HUB_OFFLINE"]="1";
            start.EnvironmentVariables["QT_PLUGIN_PATH"]=Path.Combine(dir,@"runtime\Lib\site-packages\PyQt6\Qt6\plugins");
            start.EnvironmentVariables["PATH"]=Path.Combine(dir,@"runtime\Lib\site-packages\PyQt6\Qt6\bin")+";"+Environment.SystemDirectory+";"+Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            Process.Start(start);
        } catch(Exception e) {
            MessageBox.Show(e.Message,"ReadLuma",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }
    }
}
