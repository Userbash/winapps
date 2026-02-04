# set_network.ps1
# This script configures the network adapter inside the Windows VM.
# It sets the MTU to 1500 and disables various hardware offloading features.

Write-Host "Starting network configuration script..."

# Get the VirtIO network adapter
$adapter = Get-NetAdapter | Where-Object {$_.DriverDescription -like "Virtio*"}

if ($adapter) {
    Write-Host "Found VirtIO network adapter: $($adapter.Name)"

    # Set MTU to 1500
    # Note: "*JumboPacket" or "Maximum Transmission Unit" might be driver-dependent.
    # Attempting common methods. If this fails, a more specific keyword might be needed.
    try {
        Set-NetAdapterAdvancedProperty -Name $adapter.Name -DisplayName "Maximum Transmission Unit" -RegistryKeyword "*MTU" -RegistryValue 1500 -ErrorAction Stop
        Write-Host "Successfully set MTU to 1500 for $($adapter.Name)."
    } catch {
        Write-Warning "Could not set MTU using '*MTU' for $($adapter.Name). Trying '*JumboPacket'."
        try {
            Set-NetAdapterAdvancedProperty -Name $adapter.Name -DisplayName "Jumbo Packet" -RegistryKeyword "*JumboPacket" -RegistryValue 1500 -ErrorAction Stop
            Write-Host "Successfully set MTU (Jumbo Packet) to 1500 for $($adapter.Name)."
        } catch {
            Write-Error "Failed to set MTU for $($adapter.Name): $($_.Exception.Message)"
        }
    }


    # Disable hardware offloading (LSO/Checksum)
    Write-Host "Disabling hardware offloading for $($adapter.Name)..."
    $offloadProperties = @(
        "*IPChecksumOffloadIPv4",
        "*TCPChecksumOffloadIPv4",
        "*TCPChecksumOffloadIPv6",
        "*UDPChecksumOffloadIPv4",
        "*UDPChecksumOffloadIPv6",
        "*LsoV2IPv4",
        "*LsoV2IPv6",
        "*RxCoalescing" # Commonly disabled with other offloads
    )

    foreach ($prop in $offloadProperties) {
        try {
            # Check if the property exists before trying to set it
            $currentValue = (Get-NetAdapterAdvancedProperty -Name $adapter.Name -RegistryKeyword $prop -ErrorAction SilentlyContinue).RegistryValue
            if ($null -ne $currentValue) {
                Set-NetAdapterAdvancedProperty -Name $adapter.Name -RegistryKeyword $prop -RegistryValue 0 -ErrorAction Stop
                Write-Host "  - Disabled $($prop)."
            } else {
                Write-Host "  - Property $($prop) not found or not applicable for $($adapter.Name), skipping."
            }
        } catch {
            Write-Warning "  - Failed to disable $($prop) for $($adapter.Name): $($_.Exception.Message)"
        }
    }
} else {
    Write-Error "Could not find VirtIO network adapter. Network configuration skipped."
}

Write-Host "Network configuration script finished."