const axios = require('axios');

async function clearBOQ() {
    const baseURL = 'http://80.225.193.121:3000';
    try {
        console.log('Fetching BOQ items...');
        const response = await axios.get(`${baseURL}/api/boq`);
        const boq = response.data;
        const keys = Object.keys(boq);
        
        console.log(`Found ${keys.length} items. Deleting...`);
        
        for (const key of keys) {
            try {
                // Encode the key properly for URL
                const encodedKey = encodeURIComponent(key);
                await axios.delete(`${baseURL}/api/boq/${encodedKey}`);
                console.log(`Deleted: ${key}`);
            } catch (err) {
                console.error(`Failed to delete ${key}: ${err.message}`);
            }
        }
        
        console.log('Clearing BOQ data (progress)...');
        const dataResponse = await axios.get(`${baseURL}/api/boqdata`);
        const boqData = dataResponse.data;
        // boqdata structure: { building: { boqNo: [ { qty, date } ] } }
        for (const building in boqData) {
            for (const boqNo in boqData[building]) {
                const entries = boqData[building][boqNo];
                for (let i = entries.length - 1; i >= 0; i--) {
                    try {
                        const b = encodeURIComponent(building);
                        const n = encodeURIComponent(boqNo);
                        await axios.delete(`${baseURL}/api/boqdata/${b}/${n}/${i}`);
                        console.log(`Deleted progress: ${building} | ${boqNo} | index ${i}`);
                    } catch (err) {
                        console.error(`Failed to delete progress ${building}|${boqNo}|${i}: ${err.message}`);
                    }
                }
            }
        }
        
        console.log('Verification:');
        const verifyBOQ = await axios.get(`${baseURL}/api/boq`);
        const verifyData = await axios.get(`${baseURL}/api/boqdata`);
        console.log('BOQ items left:', Object.keys(verifyBOQ.data).length);
        console.log('BOQ data entries left:', Object.keys(verifyData.data).length);
        
    } catch (err) {
        console.error('Error:', err.message);
    }
}

clearBOQ();
