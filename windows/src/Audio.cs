// Repère les processus qui jouent du son (musique, vidéo, appel Teams ou Discord),
// pour ne jamais les fermer ni les dégonfler.
//
// Passe par l'API Core Audio (COM) : on parcourt les sessions audio de chaque
// sortie active et on garde celles à l'état « actif ». Les interfaces sont
// redéclarées ici dans l'ordre exact de leur table de méthodes (audiopolicy.h,
// mmdeviceapi.h) : changer cet ordre ferait appeler la mauvaise méthode.

using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace RamWatch
{
    internal static class Audio
    {
        private const int SORTIE = 0;               // eRender
        private const int PERIPHERIQUE_ACTIF = 1;   // DEVICE_STATE_ACTIVE
        private const int CLSCTX_ALL = 23;
        private const int SESSION_ACTIVE = 1;       // AudioSessionStateActive

        /// <summary>Identifiants des processus dont une session audio joue en ce moment.</summary>
        public static HashSet<int> PidsQuiJouent()
        {
            HashSet<int> pids = new HashSet<int>();
            IMMDeviceEnumerator enumerateur = null;
            IMMDeviceCollection sorties = null;
            try
            {
                enumerateur = (IMMDeviceEnumerator)new MMDeviceEnumeratorCom();
                if (enumerateur.EnumAudioEndpoints(SORTIE, PERIPHERIQUE_ACTIF, out sorties) != 0) return pids;
                int nbSorties;
                sorties.GetCount(out nbSorties);
                for (int i = 0; i < nbSorties; i++)
                {
                    IMMDevice sortie;
                    if (sorties.Item(i, out sortie) != 0) continue;
                    try { AjouterSessionsActives(sortie, pids); }
                    finally { Marshal.ReleaseComObject(sortie); }
                }
            }
            // Pas de carte son, service audio arrêté : aucune protection audio, le reste continue.
            catch (COMException) { }
            finally
            {
                if (sorties != null) Marshal.ReleaseComObject(sorties);
                if (enumerateur != null) Marshal.ReleaseComObject(enumerateur);
            }
            return pids;
        }

        private static void AjouterSessionsActives(IMMDevice sortie, HashSet<int> pids)
        {
            Guid iid = typeof(IAudioSessionManager2).GUID;
            object objet;
            if (sortie.Activate(ref iid, CLSCTX_ALL, IntPtr.Zero, out objet) != 0) return;
            IAudioSessionManager2 gestionnaire = (IAudioSessionManager2)objet;
            IAudioSessionEnumerator sessions = null;
            try
            {
                if (gestionnaire.GetSessionEnumerator(out sessions) != 0) return;
                int nbSessions;
                sessions.GetCount(out nbSessions);
                for (int j = 0; j < nbSessions; j++)
                {
                    IAudioSessionControl2 session;
                    if (sessions.GetSession(j, out session) != 0) continue;
                    try
                    {
                        int etat;
                        uint pid;
                        if (session.GetState(out etat) == 0 && etat == SESSION_ACTIVE
                            && session.GetProcessId(out pid) == 0 && pid != 0)
                            pids.Add((int)pid);
                    }
                    finally { Marshal.ReleaseComObject(session); }
                }
            }
            finally
            {
                if (sessions != null) Marshal.ReleaseComObject(sessions);
                Marshal.ReleaseComObject(gestionnaire);
            }
        }

        // --- Interfaces COM -------------------------------------------------

        [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
        private class MMDeviceEnumeratorCom { }

        [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IMMDeviceEnumerator
        {
            [PreserveSig] int EnumAudioEndpoints(int flux, int etats, out IMMDeviceCollection peripheriques);
            [PreserveSig] int GetDefaultAudioEndpoint(int flux, int role, out IMMDevice peripherique);
            [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id, out IMMDevice peripherique);
            [PreserveSig] int RegisterEndpointNotificationCallback(IntPtr client);
            [PreserveSig] int UnregisterEndpointNotificationCallback(IntPtr client);
        }

        [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IMMDeviceCollection
        {
            [PreserveSig] int GetCount(out int nombre);
            [PreserveSig] int Item(int index, out IMMDevice peripherique);
        }

        [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IMMDevice
        {
            [PreserveSig] int Activate(ref Guid iid, int contexte, IntPtr parametres,
                [MarshalAs(UnmanagedType.IUnknown)] out object interfaceObtenue);
            [PreserveSig] int OpenPropertyStore(int acces, out IntPtr proprietes);
            [PreserveSig] int GetId(out IntPtr id);
            [PreserveSig] int GetState(out int etat);
        }

        [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IAudioSessionManager2
        {
            // Méthodes héritées d'IAudioSessionManager, à garder en tête de table.
            [PreserveSig] int GetAudioSessionControl(IntPtr guidSession, uint options, out IntPtr controle);
            [PreserveSig] int GetSimpleAudioVolume(IntPtr guidSession, uint options, out IntPtr volume);
            [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator sessions);
            [PreserveSig] int RegisterSessionNotification(IntPtr client);
            [PreserveSig] int UnregisterSessionNotification(IntPtr client);
            [PreserveSig] int RegisterDuckNotification([MarshalAs(UnmanagedType.LPWStr)] string idSession, IntPtr client);
            [PreserveSig] int UnregisterDuckNotification(IntPtr client);
        }

        [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IAudioSessionEnumerator
        {
            [PreserveSig] int GetCount(out int nombre);
            [PreserveSig] int GetSession(int index, out IAudioSessionControl2 session);
        }

        [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IAudioSessionControl2
        {
            // Méthodes héritées d'IAudioSessionControl.
            [PreserveSig] int GetState(out int etat);
            [PreserveSig] int GetDisplayName(out IntPtr nom);
            [PreserveSig] int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string nom, IntPtr contexte);
            [PreserveSig] int GetIconPath(out IntPtr chemin);
            [PreserveSig] int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string chemin, IntPtr contexte);
            [PreserveSig] int GetGroupingParam(out Guid groupe);
            [PreserveSig] int SetGroupingParam(ref Guid groupe, IntPtr contexte);
            [PreserveSig] int RegisterAudioSessionNotification(IntPtr client);
            [PreserveSig] int UnregisterAudioSessionNotification(IntPtr client);
            // Méthodes propres à IAudioSessionControl2.
            [PreserveSig] int GetSessionIdentifier(out IntPtr id);
            [PreserveSig] int GetSessionInstanceIdentifier(out IntPtr id);
            [PreserveSig] int GetProcessId(out uint pid);
            [PreserveSig] int IsSystemSoundsSession();
            [PreserveSig] int SetDuckingPreference(bool desactiver);
        }
    }
}
