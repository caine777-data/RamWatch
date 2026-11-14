// Cadre de tests de RamWatch (0.9.1) : un petit lanceur maison plutôt qu'un framework.
//
// Pourquoi maison : RamWatch se compile avec le csc fourni par Windows, sans SDK ni NuGet
// (voir AGENTS.md). Un framework de tests ajouterait une dépendance à télécharger ; ce lanceur
// tient en une page et se compile avec la même commande que l'appli.
//
// Règles :
// - Chaque classe dont le nom finit par « Tests » est parcourue ; chacune de ses méthodes
//   publiques statiques sans paramètre est un test.
// - Avant chaque test, l'horloge est remise à une date fixe et le dossier de données vidé :
//   les tests ne dépendent ni de l'heure réelle ni de l'ordre dans lequel ils passent.
// - Les tests n'écrivent jamais dans le dossier réel de RamWatch (%APPDATA%\RamWatch) :
//   RAMWATCH_DOSSIER pointe vers un dossier temporaire, vérifié avant le premier test.

using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Threading;

namespace RamWatch.Tests
{
    internal static class Lanceur
    {
        private static int Main()
        {
            // À fixer avant le premier accès à Reglages, dont le dossier est lu une fois pour toutes.
            string dossier = Path.Combine(Path.GetTempPath(), "RamWatch-tests-" + Guid.NewGuid().ToString("N"));
            Environment.SetEnvironmentVariable("RAMWATCH_DOSSIER", dossier);
            try { return Executer(dossier); }
            finally { try { Directory.Delete(dossier, true); } catch (IOException) { } }
        }

        // NoInlining : le premier accès à Reglages doit avoir lieu ici, après la variable d'environnement.
        [MethodImpl(MethodImplOptions.NoInlining)]
        private static int Executer(string dossier)
        {
            if (!string.Equals(Reglages.Dossier, dossier, StringComparison.OrdinalIgnoreCase))
            {
                Console.Error.WriteLine("ARRÊT : les tests écriraient dans " + Reglages.Dossier + " au lieu d'un dossier temporaire.");
                return 2;
            }
            // Les chiffres affichés sont en français (« 1,5 Go ») ; la machine de la CI est en anglais.
            Thread.CurrentThread.CurrentCulture = new CultureInfo("fr-FR");
            Console.OutputEncoding = System.Text.Encoding.UTF8; // « ÉCHEC » lisible dans PowerShell et la CI

            MethodInfo[] tests = typeof(Lanceur).Assembly.GetTypes()
                .Where(t => t.Namespace == "RamWatch.Tests" && t.Name.EndsWith("Tests"))
                .OrderBy(t => t.Name)
                .SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.Static).Where(m => m.GetParameters().Length == 0))
                .ToArray();

            int echecs = 0;
            Stopwatch chrono = Stopwatch.StartNew();
            foreach (MethodInfo test in tests)
            {
                HorlogeTest.Remettre();
                if (Directory.Exists(dossier)) Directory.Delete(dossier, true);
                Directory.CreateDirectory(dossier);
                try
                {
                    test.Invoke(null, null);
                    Console.WriteLine("  ok     " + test.DeclaringType.Name + "." + test.Name);
                }
                catch (TargetInvocationException e)
                {
                    echecs++;
                    Console.WriteLine("  ÉCHEC  " + test.DeclaringType.Name + "." + test.Name);
                    Console.WriteLine("         " + e.InnerException.Message);
                    if (!(e.InnerException is EchecTest)) Console.WriteLine(e.InnerException.StackTrace);
                }
            }
            Console.WriteLine();
            Console.WriteLine(tests.Length + " tests, " + echecs + " échec(s), " + chrono.ElapsedMilliseconds + " ms");
            return echecs == 0 ? 0 : 1;
        }
    }

    /// <summary>Horloge que les tests avancent à la main (voir src\Horloge.cs).</summary>
    internal static class HorlogeTest
    {
        // Un lundi midi : loin de minuit, pour qu'aucun test ne change de jour par accident.
        public static readonly DateTime Depart = new DateTime(2026, 11, 16, 12, 0, 0);
        private static DateTime _maintenant;

        public static DateTime Maintenant { get { return _maintenant; } }

        public static void Remettre()
        {
            _maintenant = Depart;
            Horloge.Maintenant = () => _maintenant;
        }

        public static void Avancer(TimeSpan duree) { _maintenant += duree; }
        public static void AvancerSecondes(double s) { Avancer(TimeSpan.FromSeconds(s)); }
        public static void AvancerMinutes(double min) { Avancer(TimeSpan.FromMinutes(min)); }
    }

    internal sealed class EchecTest : Exception
    {
        public EchecTest(string message) : base(message) { }
    }

    internal static class Verifier
    {
        public static void Vrai(bool condition, string quoi)
        {
            if (!condition) throw new EchecTest(quoi);
        }

        public static void Faux(bool condition, string quoi) { Vrai(!condition, quoi); }

        public static void Egal<T>(T attendu, T obtenu, string quoi)
        {
            if (!Equals(attendu, obtenu))
                throw new EchecTest(quoi + " : attendu « " + attendu + " », obtenu « " + obtenu + " »");
        }
    }

    /// <summary>Fabrique des groupes de processus fictifs, avec des valeurs neutres par défaut.</summary>
    internal static class Fictif
    {
        public const long MO = 1024L * 1024;
        // Identifiants hors de portée des vrais processus : aucun appel à Windows ne peut les atteindre.
        private static int _prochainPid = 900000;

        public static GroupeProcessus Groupe(string nom, long mo = 100, double coeurs = 0, double inactifMin = 0)
        {
            GroupeProcessus g = new GroupeProcessus
            {
                Nom = nom,
                Libelle = nom,
                PriveeOctets = mo * MO,
                Coeurs = coeurs,
                DerniereActivite = HorlogeTest.Maintenant.AddMinutes(-inactifMin)
            };
            g.Ids.Add(Interlocked.Increment(ref _prochainPid));
            return g;
        }
    }
}
